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
            if row["status"] == OrderStatus.PENDING_PAYMENT:
                row = self.execute(
                    "UPDATE {schema}.orders SET status='CONFIRMED' WHERE id=%s "
                    "RETURNING id,status,snapshot,cash_collected_at", (order_id,),
                ).fetchone()
                self.execute(
                    "INSERT INTO {schema}.outbox (order_id,event_type,payload) VALUES (%s,%s,%s)",
                    (order_id, "order.confirmed.v1",
                     Jsonb({"order_id": str(order_id), "tenant_id": tenant_id})),
                )
            return row

    def with_requests(self, rows):
        if not rows:
            return rows
        by_id = {row["id"]: row for row in rows}
        for row in rows:
            row["requests"] = []
        requests = self.execute(
            "SELECT order_id,sku,kind,message,rating FROM {schema}.customer_requests WHERE order_id=ANY(%s) "
            "ORDER BY created_at", (list(by_id),),
        ).fetchall()
        for item in requests:
            by_id[item.pop("order_id")]["requests"].append(item)
        return rows

    def list_orders(self, cursor: UUID | None, limit: int) -> list[dict]:
        return self.with_requests(self.execute(
            "SELECT id,status,snapshot,cash_collected_at FROM {schema}.orders "
            "WHERE %s::uuid IS NULL OR (created_at,id) < "
            "(SELECT created_at,id FROM {schema}.orders WHERE id=%s) "
            "ORDER BY created_at DESC,id DESC LIMIT %s",
            (cursor, cursor, limit),
        ).fetchall())

    def fulfil(self, order_id: UUID, target: OrderStatus | None) -> dict | None:
        with self.connection.transaction():
            row = self.execute(
                "SELECT id,status,snapshot,cash_collected_at FROM {schema}.orders WHERE id=%s FOR UPDATE",
                (order_id,),
            ).fetchone()
            if row is None:
                return None
            if row["snapshot"].get("payment_method") != "COD":
                raise PurchaseConflict("Order does not use cash on delivery")
            if target is None:
                if row["status"] != OrderStatus.DELIVERED:
                    raise PurchaseConflict("Cash collection requires a delivered order")
                return self.execute(
                    "UPDATE {schema}.orders SET cash_collected_at=COALESCE(cash_collected_at,now()) "
                    "WHERE id=%s RETURNING id,status,snapshot,cash_collected_at", (order_id,),
                ).fetchone()
            if row["status"] == target:
                return row
            if next_fulfilment_status(row["status"]) != target:
                raise PurchaseConflict("Invalid fulfilment transition")
            if target == OrderStatus.DELIVERED:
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
        return True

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
            "SELECT id,created_at,status,snapshot,return_deadlines FROM {schema}.orders "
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
