import json
from datetime import datetime
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from orders.config.settings import database_address, secrets_directory
from orders.domain import OrderStatus, next_fulfilment_status


class PurchaseConflict(Exception):
    pass


class OrderRepository:
    def __init__(self, connection, schema: str):
        self.connection = connection
        self.schema = sql.Identifier(schema)

    def execute(self, query: str, parameters: tuple):
        return self.connection.execute(sql.SQL(query).format(schema=self.schema), parameters)

    def get(self, order_id: UUID) -> dict | None:
        row = self.execute(
            "SELECT id,status,snapshot FROM {schema}.orders WHERE id=%s", (order_id,),
        ).fetchone()
        return row

    def confirm_cod(self, order_id: UUID, tenant_id: str) -> dict | None:
        with self.connection.transaction():
            row = self.execute(
                "SELECT id,status,snapshot,cash_collected_at FROM {schema}.orders WHERE id=%s FOR UPDATE",
                (order_id,),
            ).fetchone()
            if row is None:
                return None
            if row["snapshot"].get("payment_method") != "COD":
                raise PurchaseConflict("Order does not use cash on delivery")
            if row["status"] in (OrderStatus.CANCEL_PENDING, OrderStatus.CANCELLED):
                raise PurchaseConflict("Order cancellation has started")
            if row["status"] == OrderStatus.PENDING_PAYMENT:
                row = self.execute(
                    "UPDATE {schema}.orders SET status='CONFIRMED' WHERE id=%s "
                    "RETURNING id,status,snapshot,cash_collected_at", (order_id,),
                ).fetchone()
                self.emit(order_id, "order.confirmed.v1", tenant_id=str(tenant_id))
            return row

    def begin_cancel(self, order_id, customer, actor, reason):
        row = self.execute(
            "SELECT status,snapshot->>'payment_method' AS method,cash_collected_at "
            "FROM {schema}.orders WHERE id=%s AND (%s::text IS NULL OR snapshot->>'customer_subject'=%s) "
            "FOR UPDATE", (order_id, customer, customer),
        ).fetchone()
        if not row:
            raise LookupError("Order not found")
        if row["status"] == OrderStatus.CANCELLED:
            return None
        if (row["status"] not in {OrderStatus.PENDING_PAYMENT, OrderStatus.CONFIRMED,
                                  OrderStatus.PACKED, OrderStatus.CANCEL_PENDING}
                or row["cash_collected_at"] or row["method"] != "COD"):
            raise PurchaseConflict("Order cannot be cancelled")
        keys = self.execute(
            "SELECT request_key FROM {schema}.order_requests WHERE order_id=%s LIMIT 2", (order_id,),
        ).fetchall()
        if len(keys) != 1:
            raise PurchaseConflict("Order requires stock reconciliation")
        if row["status"] != OrderStatus.CANCEL_PENDING:
            self.execute(
                "UPDATE {schema}.orders SET status='CANCEL_PENDING',cancellation_reason=%s,"
                "cancellation_actor=%s,cancellation_subject=%s,cancellation_requested_at=now() WHERE id=%s",
                (reason, "Customer" if customer else "Store", actor, order_id),
            )
        return keys[0]["request_key"]

    def finish_cancel(self, order_id, tenant):
        changed = self.execute(
            "UPDATE {schema}.orders SET status='CANCELLED',cancelled_at=now() "
            "WHERE id=%s AND status='CANCEL_PENDING'", (order_id,),
        ).rowcount
        if changed:
            self.emit(order_id, "order.cancelled.v1", tenant_id=str(tenant))

    def emit(self, order_id, event_type, occurrence="", **metadata):
        self.execute(
            "INSERT INTO {schema}.outbox(order_id,event_type,occurrence,payload,created_at,notification_due) "
            "VALUES (%s,%s,%s,%s,clock_timestamp(),clock_timestamp())",
            (order_id, event_type, occurrence, Jsonb({"order_id": str(order_id), **metadata})),
        )

    def with_requests(self, rows):
        if not rows:
            return rows
        by_id = {row["id"]: row for row in rows}
        for row in rows:
            row["requests"] = []
        staff = "delivery_attempt" in rows[0]
        events = self.execute(
            "SELECT order_id,attempt,action,reason,sku,disposition,recorded_at "
            "FROM {schema}.delivery_history WHERE order_id=ANY(%s) ORDER BY recorded_at", (list(by_id),),
        ).fetchall()
        for event in events:
            if staff or event["action"] != "INSPECT":
                by_id[event.pop("order_id")].setdefault("delivery_history", []).append(event)
        requests = self.execute(
            "SELECT r.order_id,r.sku,r.kind,r.message,r.rating,h.reason,h.disposition,h.replacement_id,"
            "CASE WHEN r.kind IN ('return','replacement') THEN COALESCE(h.stage,'REQUESTED') END AS stage,"
            "COALESCE(h.recorded_at,r.created_at) AS updated_at "
            "FROM {schema}.customer_requests r LEFT JOIN LATERAL ("
            "SELECT stage,reason,disposition,recorded_at,replacement_id FROM {schema}.return_history "
            "WHERE order_id=r.order_id AND sku=r.sku AND kind=r.kind ORDER BY sequence DESC LIMIT 1"
            ") h ON true WHERE r.order_id=ANY(%s) ORDER BY r.created_at", (list(by_id),),
        ).fetchall()
        refunds = {}
        if any(r["stage"] in {"COMPLETED", "REFUND_REQUESTED"} for r in requests):
            for refund in self.execute(
                "SELECT order_id,sku,amount_minor,currency,created_at,stage,reason,reference,recorded_at "
                "FROM {schema}.cod_refunds f LEFT JOIN {schema}.refund_events e ON e.refund_id=f.id "
                "WHERE f.order_id=ANY(%s) ORDER BY e.sequence", (list(by_id),),
            ).fetchall():
                info = refunds.setdefault((refund["order_id"], refund["sku"]), {
                    "amount_minor": refund["amount_minor"], "stage": "PENDING",
                    "history": [{"stage": "PENDING", "recorded_at": refund["created_at"]}],
                })
                if refund["stage"]:
                    info.update(stage=refund["stage"], reason=refund["reason"], reference=refund["reference"])
                    info["history"].append({"stage": refund["stage"], "recorded_at": refund["recorded_at"]})
        for item in requests:
            if item["kind"] in {"return", "replacement"}:
                item["refund"] = refunds.get((item["order_id"], item["sku"]))
            by_id[item.pop("order_id")]["requests"].append(item)
        return rows

    def notification_products(self, event_ids, subject):
        # Read names at purchase time. Return and refund events refer to one line only.
        rows = self.execute("""
            SELECT e.id, o.snapshot->'lines' AS lines,
                CASE WHEN e.event_type LIKE 'refund.%%' THEN f.sku
                     WHEN e.event_type LIKE 'return.%%' OR e.event_type LIKE 'replacement.%%'
                     THEN e.occurrence END AS sku
            FROM {schema}.outbox e JOIN {schema}.orders o ON o.id=e.order_id
            LEFT JOIN {schema}.cod_refunds f ON f.order_id=e.order_id AND f.id::text=e.occurrence
            WHERE e.id=ANY(%s) AND (%s::text IS NULL OR o.snapshot->>'customer_subject'=%s)
        """, (event_ids, subject, subject)).fetchall()
        result = {}
        for row in rows:
            names = [line["name"] for line in row["lines"] or []
                     if line.get("name") and (not row["sku"] or line["sku"] == row["sku"])]
            if names:
                result[row["id"]] = {"name": names[0], "more": len(names) - 1}
        return result

    def list_orders(self, cursor: UUID | None, limit: int, start=None, end=None, status=None, order_id=None) -> list[dict]:
        return self.with_requests(self.execute(
            "SELECT id,created_at,status,snapshot,delivery_attempt,cash_collected_at,cancellation_reason,cancellation_actor,cancelled_at "
            "FROM {schema}.orders WHERE (%s::uuid IS NULL OR (created_at,id) < "
            "(SELECT created_at,id FROM {schema}.orders WHERE id=%s)) "
            "AND (%s::timestamptz IS NULL OR created_at >= %s) "
            "AND (%s::timestamptz IS NULL OR created_at < %s) "
            "AND (%s::text IS NULL OR status = %s) AND (%s::uuid IS NULL OR id=%s) "
            "ORDER BY created_at DESC,id DESC LIMIT %s",
            (cursor, cursor, start, start, end, end, status, status, order_id, order_id, limit),
        ).fetchall())

    def fulfil(self, order_id: UUID, target: OrderStatus | None, attempt: int = 1) -> dict | None:
        with self.connection.transaction():
            row = self.execute(
                "SELECT id,status,snapshot,cash_collected_at,delivery_attempt FROM {schema}.orders WHERE id=%s FOR UPDATE",
                (order_id,),
            ).fetchone()
            if row is None:
                return None
            method = row["snapshot"].get("payment_method")
            if method != "COD" and (target is None or method != "REPLACEMENT"):
                raise PurchaseConflict("Order does not use cash on delivery")
            if target is None:
                if row["status"] != OrderStatus.DELIVERED:
                    raise PurchaseConflict("Cash collection requires a delivered order")
                collected = self.execute(
                    "UPDATE {schema}.orders SET cash_collected_at=COALESCE(cash_collected_at,now()) "
                    "WHERE id=%s RETURNING id,status,snapshot,cash_collected_at", (order_id,),
                ).fetchone()
                self.queue_refunds(order_id)
                return collected
            if target == OrderStatus.DELIVERED and row["delivery_attempt"] != attempt:
                raise PurchaseConflict("Delivery attempt changed. Refresh orders.")
            if row["status"] == target:
                return row
            if next_fulfilment_status(row["status"]) != target:
                raise PurchaseConflict("Invalid fulfilment transition")
            self.emit(order_id, f"order.{target.value.lower()}.v1")
            if target == OrderStatus.DELIVERED and method == "COD":
                return self.execute(
                    "UPDATE {schema}.orders SET status='DELIVERED',delivered_at=now(),return_deadlines=("
                    "SELECT jsonb_object_agg(l->>'sku',now()+make_interval(days=>COALESCE(p.return_days,10))) "
                    "FROM jsonb_array_elements(snapshot->'lines') l LEFT JOIN {schema}.product_return_policy p "
                    "ON p.product_id=(l->>'product_id')::uuid) WHERE id=%s RETURNING id,status,snapshot,cash_collected_at",
                    (order_id,),
                ).fetchone()
            return self.execute(
                "UPDATE {schema}.orders SET status=%s WHERE id=%s "
                "RETURNING id,status,snapshot,cash_collected_at", (target.value, order_id),
            ).fetchone()

    def create(self, quote_id: UUID, snapshot: dict, request_key: UUID, tenant_id: str,
               expires_at: datetime | None = None) -> dict:
        with self.connection.transaction():
            self.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                         (f"{self.schema.as_string(self.connection)}:order:{quote_id}",))
            created = self.execute(
                "INSERT INTO {schema}.orders (quote_id,snapshot) SELECT %s,%s WHERE %s::timestamptz IS NULL OR %s::timestamptz > clock_timestamp() "
                "ON CONFLICT (quote_id) DO NOTHING RETURNING id,status,snapshot",
                (quote_id, Jsonb(snapshot), expires_at, expires_at),
            ).fetchone()
            row = created or self.execute(
                "SELECT id,status,snapshot FROM {schema}.orders WHERE quote_id=%s",
                (quote_id,),
            ).fetchone()
            if row is None:
                raise PurchaseConflict("Stock reservation expired")
            if row["status"] in (OrderStatus.CANCELLED, OrderStatus.CANCEL_PENDING):
                raise PurchaseConflict("Order cancellation has started")
            if row["snapshot"] != snapshot:
                raise PurchaseConflict("Quote already used with a different snapshot")

            claimed = self.execute(
                "INSERT INTO {schema}.order_requests (request_key,order_id) VALUES (%s,%s) "
                "ON CONFLICT (request_key) DO NOTHING RETURNING order_id",
                (request_key, row["id"]),
            ).fetchone()
            if claimed is None:
                existing = self.execute(
                    "SELECT order_id FROM {schema}.order_requests WHERE request_key=%s",
                    (request_key,),
                ).fetchone()
                if existing["order_id"] != row["id"]:
                    raise PurchaseConflict("Idempotency key already used for another quote")

            if created:
                self.execute(
                    "INSERT INTO {schema}.outbox (order_id,event_type,payload) VALUES (%s,%s,%s)",
                    (row["id"], "order.pending.v1",
                     Jsonb({"order_id": str(row["id"]), "tenant_id": tenant_id})),
                )
            return row


    def submit_request(self, order_id, subject, request):
        order = self.execute(
            "SELECT status,snapshot,(return_deadlines->>%s)::timestamptz > clock_timestamp() AS return_open FROM {schema}.orders WHERE id=%s AND snapshot->>'customer_subject'=%s",
            (request["sku"], order_id, subject),
        ).fetchone()
        if not order or not any(line["sku"] == request["sku"] for line in order["snapshot"]["lines"]):
            return False
        if order["status"] != OrderStatus.DELIVERED:
            raise PurchaseConflict("Available after delivery")
        if request["kind"] in ("return","replacement") and not order["return_open"]:
            raise PurchaseConflict("The return window is closed")
        product = next(line for line in order["snapshot"]["lines"] if line["sku"] == request["sku"])
        inserted = self.execute(
            "INSERT INTO {schema}.customer_requests(order_id,sku,kind,message,product_id,rating) VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT DO NOTHING RETURNING order_id",
            (order_id, request["sku"], request["kind"], request["message"], product["product_id"], request.get("rating")),
        ).fetchone()
        if not inserted:
            raise PurchaseConflict("A request or feedback has already been submitted")
        if request["kind"] in {"return", "replacement"}:
            self.emit(order_id, f"{request['kind']}.requested.v1", request["sku"])
        return True

    def delivery_limit(self, maximum=None):
        if maximum is not None:
            self.execute("UPDATE {schema}.delivery_policy SET max_attempts=%s WHERE singleton", (maximum,))
        return self.execute("SELECT max_attempts FROM {schema}.delivery_policy WHERE singleton", ()).fetchone()["max_attempts"]

    def delivery_state(self, order_id):
        row = self.execute(
            "SELECT status,delivery_attempt,snapshot,cash_collected_at FROM {schema}.orders WHERE id=%s FOR UPDATE",
            (order_id,),
        ).fetchone()
        if not row:
            raise LookupError("Order unavailable")
        events = self.execute(
            "SELECT action,attempt,sku,disposition,reason FROM {schema}.delivery_history WHERE order_id=%s",
            (order_id,),
        ).fetchall()
        return row, events

    def change_delivery(self, order_id, change, staff_id, status):
        self.execute(
            "INSERT INTO {schema}.delivery_history(order_id,attempt,action,reason,sku,disposition,staff_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (order_id, change.attempt, change.action, change.reason, change.sku or "", change.disposition, staff_id),
        )
        self.execute(
            "UPDATE {schema}.orders SET status=%s,delivery_attempt=%s WHERE id=%s",
            (status, change.attempt + int(change.action == "RETRY"), order_id),
        )

        if change.action != "INSPECT":
            self.emit(order_id, f"order.{status.value.lower()}.v1", str(change.attempt))

    def lock_return(self, order_id, sku):
        order = self.execute(
            "SELECT status FROM {schema}.orders WHERE id=%s FOR UPDATE", (order_id,),
        ).fetchone()
        if not order or order["status"] != OrderStatus.DELIVERED:
            return None
        return self.execute(
            "SELECT r.kind, COALESCE(h.stage,'REQUESTED') AS stage, h.disposition, h.reason "
            "FROM {schema}.customer_requests r LEFT JOIN LATERAL ("
            "SELECT stage, disposition, reason FROM {schema}.return_history "
            "WHERE order_id=r.order_id AND sku=r.sku ORDER BY sequence DESC LIMIT 1"
            ") h ON true WHERE r.order_id=%s AND r.sku=%s AND r.kind IN ('return','replacement')",
            (order_id, sku),
        ).fetchone()

    def return_line(self, order_id, sku):
        keys = self.execute(
            "SELECT request_key FROM {schema}.order_requests WHERE order_id=%s LIMIT 2", (order_id,),
        ).fetchall()
        snapshot = self.get(order_id)["snapshot"]
        lines = [line for line in snapshot["lines"] if line["sku"] == sku]
        if len(keys) != 1 or len(lines) != 1 or snapshot.get("payment_method") != "COD":
            raise PurchaseConflict("Order requires stock reconciliation")
        return keys[0]["request_key"], snapshot, lines[0]

    def create_replacement(self, order_id, snapshot, line, tenant):
        replacement = {
            "replacement_for": str(order_id), "customer_subject": snapshot["customer_subject"],
            "currency": snapshot["currency"], "delivery_address": snapshot.get("delivery_address"),
            "payment_method": "REPLACEMENT", "lines": [dict(line, unit_price_minor=0, tax_minor=0)],
            "subtotal_minor": 0, "delivery_minor": 0, "total_minor": 0, "tax_minor": 0,
        }
        child = self.execute(
            "INSERT INTO {schema}.orders(quote_id,status,snapshot) "
            "VALUES(gen_random_uuid(),'CONFIRMED',%s) RETURNING id", (Jsonb(replacement),),
        ).fetchone()["id"]
        self.emit(child, "order.replacement.v1", tenant_id=str(tenant), original_id=str(order_id))
        return child

    def record_return(self, order_id, kind, change, staff_id, replacement_id=None):
        self.execute(
            "INSERT INTO {schema}.return_history(order_id,sku,kind,stage,disposition,reason,staff_id,replacement_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (order_id, change.sku, kind, change.stage, change.disposition, change.reason, staff_id, replacement_id),
        )

        # A completed replacement already emits the child order event.
        if change.stage != "INSPECTED" and not (kind == "replacement" and replacement_id):
            self.emit(order_id, f"{kind}.{change.stage.lower()}.v1", change.sku)
        if change.stage in {"COMPLETED", "REFUND_REQUESTED"}:
            self.queue_refunds(order_id)

    def queue_refunds(self, order_id):
        refunds = self.execute(
            "INSERT INTO {schema}.cod_refunds(order_id,sku,amount_minor,currency) "
            "SELECT * FROM {schema}.eligible_cod_refunds WHERE order_id=%s "
            "ON CONFLICT (order_id,sku) DO NOTHING RETURNING id", (order_id,),
        ).fetchall()
        for refund in refunds:
            self.emit(order_id, "refund.requested.v1", str(refund["id"]))

    def review_summaries(self, product_ids):
        return self.execute(
            "SELECT product_id, count(*) AS count, round(avg(rating), 1)::float AS average "
            "FROM {schema}.customer_requests WHERE kind='product_review' "
            "AND rating IS NOT NULL AND product_id = ANY(%s) GROUP BY product_id",
            (product_ids,),
        ).fetchall()

    def reviews(self, product_id, rating, since, sort, offset):
        ordering = {"recent":"created_at DESC", "oldest":"created_at ASC", "highest":"rating DESC,created_at DESC",
                    "lowest":"rating ASC,created_at DESC"}[sort]
        base = " FROM {schema}.customer_requests WHERE kind='product_review' AND rating IS NOT NULL AND product_id=%s"
        summary = self.execute("SELECT count(*) AS count,round(avg(rating),1)::float AS average"+base,(product_id,)).fetchone()
        rows = self.execute("SELECT rating,message,created_at"+base+
            " AND (%s::integer IS NULL OR rating=%s) AND (%s::date IS NULL OR created_at >= %s::date) "
            "ORDER BY "+ordering+",order_id,sku LIMIT 21 OFFSET %s",
            (product_id,rating,rating,since,since,offset)).fetchall()
        return {**summary,"items":rows[:20],"more":len(rows)>20}

    def customer_orders(self, subject, order_id, cursor, limit, q, days, unshipped):
        return self.with_requests(self.execute(
            "SELECT id,created_at,status,snapshot,return_deadlines,cancellation_reason,cancellation_actor,cancelled_at FROM {schema}.orders "
            "WHERE snapshot->>'customer_subject'=%s AND (%s::uuid IS NULL OR id=%s) "
            "AND (%s=0 OR created_at >= now()-make_interval(days => %s)) "
            "AND (NOT %s OR status IN ('PENDING_PAYMENT','CONFIRMED','PACKED')) "
            "AND (%s='' OR strpos(id::text,%s)>0 OR EXISTS (SELECT FROM jsonb_array_elements(snapshot->'lines') l "
            "WHERE strpos(lower(l->>'name'),lower(%s))>0)) "
            "AND (%s::uuid IS NULL OR (created_at,id) < (SELECT created_at,id FROM {schema}.orders "
            "WHERE id=%s AND snapshot->>'customer_subject'=%s)) "
            "ORDER BY created_at DESC,id DESC LIMIT %s",
            (subject, order_id, order_id, days, days, unshipped, q, q, q, cursor, cursor, subject, limit),
        ).fetchall())


def connect(settings: dict):
    return psycopg.connect(**settings, row_factory=dict_row, connect_timeout=3,
                           options="-c statement_timeout=5000 -c lock_timeout=3000")


def tenant_database(claims: dict) -> dict:
    prefix = "local-volume://"
    reference = claims["secret_reference"]
    filename = reference.removeprefix(prefix)
    if (not reference.startswith(prefix) or not filename
            or Path(filename).name != filename or filename in {".", ".."}):
        raise ValueError("Invalid secret reference")
    secret = json.loads((secrets_directory() / filename).read_text(encoding="utf-8"))
    return {
        **database_address(),
        "dbname": claims["database_name"],
        "user": claims["runtime_role"],
        "password": secret["runtime_password"],
    }
