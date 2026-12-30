from datetime import date
from uuid import UUID

from psycopg.rows import dict_row

from inventory.config.settings import Settings
from inventory.repositories.database import connect, identifier
from inventory.domain import InventoryConflict, InventoryNotFound, ReplacementUnavailable
from inventory.api.schemas import (
    AdjustmentCreate,
    BatchCreate,
    BatchStatusUpdate,
    ReservationCreate,
    StockReceiptCreate,
    StockItemCreate,
    WarehouseCreate,
)


class InventoryRepository:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.schema = identifier(settings.schema_name)

    def preferences(self):
        with connect(self.settings) as db:
            return db.execute(
                f"SELECT batch_tracking_enabled FROM {self.schema}.inventory_preferences WHERE singleton",
                row_factory=dict_row,
            ).fetchone()

    def set_batch_tracking(self, enabled: bool):
        with connect(self.settings) as db:
            return db.execute(
                f"UPDATE {self.schema}.inventory_preferences SET batch_tracking_enabled=%s "
                "WHERE singleton RETURNING batch_tracking_enabled",
                (enabled,), row_factory=dict_row,
            ).fetchone()

    def list_warehouses(self):
        with connect(self.settings) as db:
            return db.execute(f"SELECT id,code,name,active FROM {self.schema}.warehouses ORDER BY name", row_factory=dict_row).fetchall()

    def create_warehouse(self, payload: WarehouseCreate):
        with connect(self.settings) as db:
            try:
                row = db.execute(f"INSERT INTO {self.schema}.warehouses(code,name) VALUES (%s,%s) RETURNING id,code,name,active", (payload.code, payload.name), row_factory=dict_row).fetchone()
                db.commit(); return row
            except Exception as exc:
                db.rollback(); raise InventoryConflict("Warehouse code already exists") from exc

    def list_stock(self, sku: str | None = None):
        where, params = (" WHERE sku=%s", (sku,)) if sku else (" WHERE product_id IS NOT NULL AND warehouse_id IS NOT NULL", ())
        with connect(self.settings) as db:
            return db.execute(
                f"SELECT s.id,s.product_id,s.variant_id,s.sku,s.warehouse_id,s.on_hand,s.reserved,s.damaged,"
                f"GREATEST(0,s.on_hand-s.reserved-s.damaged-COALESCE((SELECT sum(b.on_hand-b.reserved) "
                f"FROM {self.schema}.batches b WHERE b.stock_item_id=s.id AND "
                "(b.status<>'AVAILABLE' OR (b.expires_on IS NOT NULL AND b.expires_on<current_date))),0)) "
                "AS available,s.low_stock_threshold,s.tracking_mode,s.version,s.updated_at "
                f"FROM {self.schema}.stock_items s{where} ORDER BY s.sku",
                params,
                row_factory=dict_row,
            ).fetchall()

    def available_quantity(self, product_id: UUID, variant_id: UUID | None) -> int:
        return self.available_quantities([product_id], variant_id)[product_id]

    def available_quantities(self, ids: list[UUID], variant_id: UUID | None = None) -> dict[UUID, int]:
        with connect(self.settings) as db:
            row = db.execute(
                f"""
                SELECT s.product_id, GREATEST(0, s.on_hand - b.units
                    - GREATEST(0, s.reserved - b.reserved) - s.damaged) + b.sellable
                FROM {self.schema}.stock_items s
                JOIN {self.schema}.warehouses w ON s.warehouse_id = w.id AND w.active
                CROSS JOIN LATERAL (
                    SELECT COALESCE(sum(on_hand), 0) AS units,
                           COALESCE(sum(reserved), 0) AS reserved,
                           COALESCE(sum(on_hand - reserved) FILTER (
                               WHERE status = 'AVAILABLE'
                               AND (expires_on IS NULL OR expires_on >= current_date)
                           ), 0) AS sellable
                    FROM {self.schema}.batches WHERE stock_item_id = s.id
                ) b
                WHERE s.product_id = ANY(%s) AND s.variant_id IS NOT DISTINCT FROM %s
                """,
                (ids, variant_id),
            ).fetchall()
        # Reservations support exactly one stock item per product/variant.
        quantities: dict[UUID, int] = {}
        for product_id, quantity in row:
            quantities[product_id] = 0 if product_id in quantities else int(quantity)
        return {key: quantities.get(key, 0) for key in ids}

    def create_stock_item(self, payload: StockItemCreate):
        with connect(self.settings) as db:
            if payload.tracking_mode == "BATCH_EXPIRY":
                preference = db.execute(
                    f"SELECT batch_tracking_enabled FROM {self.schema}.inventory_preferences "
                    "WHERE singleton FOR SHARE"
                ).fetchone()
                if not preference or not preference[0]:
                    raise InventoryConflict("Enable batch tracking in Inventory before setting up this product.")
            try:
                row = db.execute(f"INSERT INTO {self.schema}.stock_items(product_id,variant_id,sku,warehouse_id,low_stock_threshold,tracking_mode) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id,product_id,variant_id,sku,warehouse_id,on_hand,reserved,damaged,(on_hand-reserved-damaged) AS available,low_stock_threshold,tracking_mode,version,updated_at", (payload.product_id, payload.variant_id, payload.sku, payload.warehouse_id, payload.low_stock_threshold, payload.tracking_mode), row_factory=dict_row).fetchone()
                db.commit(); return row
            except Exception as exc:
                db.rollback(); raise InventoryConflict("SKU already exists or warehouse is invalid") from exc

    def adjust(self, stock_item_id: UUID, payload: AdjustmentCreate, actor: str):
        with connect(self.settings) as db:
            existing = db.execute(f"SELECT id,stock_item_id,movement_type,quantity_delta,reason,source_reference,actor_subject,created_at FROM {self.schema}.stock_movements WHERE idempotency_key=%s", (payload.idempotency_key,), row_factory=dict_row).fetchone()
            if existing: return existing
            item = db.execute(f"SELECT on_hand,reserved,damaged FROM {self.schema}.stock_items WHERE id=%s FOR UPDATE", (stock_item_id,), row_factory=dict_row).fetchone()
            if not item: raise InventoryNotFound("Stock item not found")
            on_hand = item["on_hand"] + (payload.quantity_delta if payload.bucket == "SELLABLE" else 0)
            damaged = item["damaged"] + (payload.quantity_delta if payload.bucket == "DAMAGED" else 0)
            if on_hand < 0 or damaged < 0 or on_hand - item["reserved"] - damaged < 0:
                raise InventoryConflict("Adjustment would make sellable inventory negative")
            db.execute(f"UPDATE {self.schema}.stock_items SET on_hand=%s,damaged=%s,version=version+1,updated_at=now() WHERE id=%s", (on_hand, damaged, stock_item_id))
            row = db.execute(f"INSERT INTO {self.schema}.stock_movements(stock_item_id,movement_type,quantity_delta,reason,source_reference,actor_subject,idempotency_key) VALUES (%s,'ADJUSTMENT',%s,%s,%s,%s,%s) RETURNING id,stock_item_id,movement_type,quantity_delta,reason,source_reference,actor_subject,created_at", (stock_item_id, payload.quantity_delta, payload.reason, payload.source_reference, actor, payload.idempotency_key), row_factory=dict_row).fetchone()
            db.commit(); return row

    def receive_simple_stock(self, stock_item_id: UUID, payload: StockReceiptCreate, actor: str):
        with connect(self.settings) as db:
            existing = db.execute(
                f"SELECT id,stock_item_id,movement_type,quantity_delta,reason,source_reference,actor_subject,created_at "
                f"FROM {self.schema}.stock_movements WHERE idempotency_key=%s",
                (payload.idempotency_key,),
                row_factory=dict_row,
            ).fetchone()
            if existing:
                return existing
            item = db.execute(
                f"SELECT tracking_mode FROM {self.schema}.stock_items WHERE id=%s FOR UPDATE",
                (stock_item_id,),
            ).fetchone()
            if not item:
                raise InventoryNotFound("Stock item not found")
            if item[0] != "SIMPLE":
                raise InventoryConflict("Batch-tracked stock must be received with a lot number")
            db.execute(
                f"UPDATE {self.schema}.stock_items SET on_hand=on_hand+%s,version=version+1,"
                "updated_at=now() WHERE id=%s",
                (payload.quantity, stock_item_id),
            )
            row = db.execute(
                f"INSERT INTO {self.schema}.stock_movements"
                "(stock_item_id,movement_type,quantity_delta,reason,source_reference,actor_subject,idempotency_key) "
                "VALUES (%s,'STOCK_RECEIPT',%s,'Stock received',%s,%s,%s) "
                "RETURNING id,stock_item_id,movement_type,quantity_delta,reason,source_reference,actor_subject,created_at",
                (
                    stock_item_id,
                    payload.quantity,
                    payload.source_reference,
                    actor,
                    payload.idempotency_key,
                ),
                row_factory=dict_row,
            ).fetchone()
            db.commit()
            return row

    def movements(self, stock_item_id: UUID, limit: int):
        with connect(self.settings) as db:
            return db.execute(f"SELECT id,stock_item_id,movement_type,quantity_delta,reason,source_reference,actor_subject,created_at FROM {self.schema}.stock_movements WHERE stock_item_id=%s ORDER BY created_at DESC LIMIT %s", (stock_item_id, limit), row_factory=dict_row).fetchall()

    def list_batches(self, stock_item_id: UUID):
        with connect(self.settings) as db:
            return db.execute(
                f"SELECT id,stock_item_id,lot_number,manufactured_on,expires_on,status,on_hand,reserved,"
                f"(on_hand-reserved) AS available,(expires_on IS NOT NULL AND expires_on<current_date) AS expired,"
                f"created_at,updated_at FROM {self.schema}.batches WHERE stock_item_id=%s "
                "ORDER BY expires_on ASC NULLS LAST,created_at,id",
                (stock_item_id,),
                row_factory=dict_row,
            ).fetchall()

    def create_batch(self, stock_item_id: UUID, payload: BatchCreate, actor: str):
        with connect(self.settings) as db:
            existing = db.execute(
                f"SELECT id FROM {self.schema}.batches WHERE receipt_idempotency_key=%s",
                (payload.idempotency_key,),
            ).fetchone()
            if existing:
                db.commit()
                return self._get_batch(existing[0])
            item = db.execute(
                f"SELECT id,tracking_mode FROM {self.schema}.stock_items WHERE id=%s FOR UPDATE",
                (stock_item_id,),
            ).fetchone()
            if not item:
                raise InventoryNotFound("Stock item not found")
            if item[1] != "BATCH_EXPIRY":
                raise InventoryConflict("This product uses simple stock tracking")
            try:
                batch_id = db.execute(
                    f"INSERT INTO {self.schema}.batches"
                    "(stock_item_id,lot_number,manufactured_on,expires_on,on_hand,receipt_idempotency_key) "
                    "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
                    (
                        stock_item_id,
                        payload.lot_number,
                        payload.manufactured_on,
                        payload.expires_on,
                        payload.quantity,
                        payload.idempotency_key,
                    ),
                ).fetchone()[0]
                db.execute(
                    f"UPDATE {self.schema}.stock_items SET on_hand=on_hand+%s,version=version+1,"
                    "updated_at=now() WHERE id=%s",
                    (payload.quantity, stock_item_id),
                )
                db.execute(
                    f"INSERT INTO {self.schema}.stock_movements"
                    "(stock_item_id,movement_type,quantity_delta,reason,source_reference,actor_subject,idempotency_key) "
                    "VALUES (%s,'BATCH_RECEIPT',%s,%s,%s,%s,%s)",
                    (
                        stock_item_id,
                        payload.quantity,
                        f"Received batch {payload.lot_number}",
                        payload.source_reference,
                        actor,
                        payload.idempotency_key,
                    ),
                )
                db.commit()
                return self._get_batch(batch_id)
            except Exception as exc:
                db.rollback()
                raise InventoryConflict("Batch lot or idempotency key already exists") from exc

    def _get_batch(self, batch_id: UUID):
        with connect(self.settings) as db:
            batch = db.execute(
                f"SELECT id,stock_item_id,lot_number,manufactured_on,expires_on,status,on_hand,reserved,"
                f"(on_hand-reserved) AS available,(expires_on IS NOT NULL AND expires_on<current_date) AS expired,"
                f"created_at,updated_at FROM {self.schema}.batches WHERE id=%s",
                (batch_id,),
                row_factory=dict_row,
            ).fetchone()
            if not batch:
                raise InventoryNotFound("Batch not found")
            return batch

    def update_batch_status(
        self, stock_item_id: UUID, batch_id: UUID, payload: BatchStatusUpdate, actor: str
    ):
        with connect(self.settings) as db:
            existing = db.execute(
                f"SELECT batch_id FROM {self.schema}.batch_events WHERE idempotency_key=%s",
                (payload.idempotency_key,),
            ).fetchone()
            if existing:
                db.commit()
                return self._get_batch(existing[0])
            batch = db.execute(
                f"SELECT status,reserved FROM {self.schema}.batches "
                "WHERE id=%s AND stock_item_id=%s FOR UPDATE",
                (batch_id, stock_item_id),
            ).fetchone()
            if not batch:
                raise InventoryNotFound("Batch not found")
            previous_status, reserved = batch
            if payload.status != "AVAILABLE" and reserved:
                raise InventoryConflict("Release or commit active reservations before blocking this batch")
            db.execute(
                f"UPDATE {self.schema}.batches SET status=%s,updated_at=now() WHERE id=%s",
                (payload.status, batch_id),
            )
            db.execute(
                f"INSERT INTO {self.schema}.batch_events"
                "(batch_id,previous_status,new_status,reason,actor_subject,idempotency_key) "
                "VALUES (%s,%s,%s,%s,%s,%s)",
                (
                    batch_id,
                    previous_status,
                    payload.status,
                    payload.reason,
                    actor,
                    payload.idempotency_key,
                ),
            )
            db.commit()
            return self._get_batch(batch_id)

    def dashboard_summary(self):
        with connect(self.settings) as db:
            return db.execute(
                f"SELECT count(*)::int AS tracked_products,"
                f"COALESCE(sum(GREATEST(0,s.on_hand-s.reserved-s.damaged-COALESCE((SELECT sum(b.on_hand-b.reserved) FROM {self.schema}.batches b WHERE b.stock_item_id=s.id AND (b.status<>'AVAILABLE' OR (b.expires_on IS NOT NULL AND b.expires_on<current_date))),0))),0)::int AS available_units,"
                "COALESCE(sum(s.reserved),0)::int AS reserved_units,"
                "COALESCE(sum(s.damaged),0)::int AS damaged_units,"
                f"count(*) FILTER (WHERE GREATEST(0,s.on_hand-s.reserved-s.damaged-COALESCE((SELECT sum(b.on_hand-b.reserved) FROM {self.schema}.batches b WHERE b.stock_item_id=s.id AND (b.status<>'AVAILABLE' OR (b.expires_on IS NOT NULL AND b.expires_on<current_date))),0))<=s.low_stock_threshold)::int AS low_stock_products,"
                f"count(*) FILTER (WHERE GREATEST(0,s.on_hand-s.reserved-s.damaged-COALESCE((SELECT sum(b.on_hand-b.reserved) FROM {self.schema}.batches b WHERE b.stock_item_id=s.id AND (b.status<>'AVAILABLE' OR (b.expires_on IS NOT NULL AND b.expires_on<current_date))),0))=0)::int AS out_of_stock_products,"
                f"(SELECT count(*)::int FROM {self.schema}.batches b WHERE b.on_hand>b.reserved AND b.expires_on BETWEEN current_date AND current_date+60) AS expiring_within_60_days,"
                f"(SELECT count(*)::int FROM {self.schema}.batches b WHERE b.on_hand>b.reserved AND b.status IN ('HOLD','RECALLED')) AS blocked_batches "
                f"FROM {self.schema}.stock_items s WHERE s.product_id IS NOT NULL AND s.warehouse_id IS NOT NULL",
                row_factory=dict_row,
            ).fetchone()

    def alerts(self, alert_type: str, limit: int):
        with connect(self.settings) as db:
            if alert_type == "EXPIRING":
                return db.execute(
                    f"SELECT 'EXPIRING' AS type,s.id AS stock_item_id,s.sku,"
                    "(b.on_hand-b.reserved)::int AS available,NULL::int AS low_stock_threshold,"
                    "b.id AS batch_id,b.lot_number,b.expires_on "
                    f"FROM {self.schema}.batches b JOIN {self.schema}.stock_items s ON s.id=b.stock_item_id "
                    "WHERE b.on_hand>b.reserved AND b.expires_on BETWEEN current_date AND current_date+60 "
                    "ORDER BY b.expires_on,b.id LIMIT %s",
                    (limit,),
                    row_factory=dict_row,
                ).fetchall()
            available = (
                f"GREATEST(0,s.on_hand-s.reserved-s.damaged-COALESCE((SELECT sum(b.on_hand-b.reserved) "
                f"FROM {self.schema}.batches b WHERE b.stock_item_id=s.id AND "
                "(b.status<>'AVAILABLE' OR (b.expires_on IS NOT NULL AND b.expires_on<current_date))),0))"
            )
            comparison = "=0" if alert_type == "OUT_OF_STOCK" else "<=s.low_stock_threshold"
            return db.execute(
                f"SELECT %s AS type,s.id AS stock_item_id,s.sku,"
                f"{available}::int AS available,"
                "s.low_stock_threshold,NULL::uuid AS batch_id,NULL::varchar AS lot_number,NULL::date AS expires_on "
                f"FROM {self.schema}.stock_items s WHERE s.product_id IS NOT NULL "
                f"AND {available}{comparison} "
                "ORDER BY available,s.sku LIMIT %s",
                (alert_type, limit),
                row_factory=dict_row,
            ).fetchall()

    def _expire(self, db) -> None:
        allocations = db.execute(
            f"SELECT a.batch_id,a.quantity FROM {self.schema}.reservation_allocations a "
            f"JOIN {self.schema}.reservations r ON r.id=a.reservation_id "
            "WHERE r.status='ACTIVE' AND r.expires_at<=now() ORDER BY a.batch_id FOR UPDATE OF r,a"
        ).fetchall()
        for batch_id, quantity in allocations:
            db.execute(
                f"UPDATE {self.schema}.batches SET reserved=reserved-%s,updated_at=now() WHERE id=%s",
                (quantity, batch_id),
            )
        lines = db.execute(f"SELECT rl.stock_item_id,rl.quantity FROM {self.schema}.reservation_lines rl JOIN {self.schema}.reservations r ON r.id=rl.reservation_id WHERE r.status='ACTIVE' AND r.expires_at<=now() ORDER BY rl.stock_item_id FOR UPDATE OF r,rl").fetchall()
        for stock_item_id, quantity in lines:
            db.execute(f"UPDATE {self.schema}.stock_items SET reserved=reserved-%s,version=version+1,updated_at=now() WHERE id=%s", (quantity, stock_item_id))
        db.execute(f"UPDATE {self.schema}.reservations SET status='EXPIRED',updated_at=now() WHERE status='ACTIVE' AND expires_at<=now()")

    def reserve(self, payload: ReservationCreate, actor: str):
        with connect(self.settings) as db:
            self._expire(db)
            existing = db.execute(f"SELECT id FROM {self.schema}.reservations WHERE idempotency_key=%s", (payload.idempotency_key,)).fetchone()
            if existing: db.commit(); return self.get_reservation(existing[0])
            reservation_id = self._reserve(db, payload, actor)
        return self.get_reservation(reservation_id)

    def _reserve(self, db, payload, actor):
        reservation_id = db.execute(f"INSERT INTO {self.schema}.reservations(idempotency_key,source_reference,status,expires_at,actor_subject) VALUES (%s,%s,'ACTIVE',now()+(%s*interval '1 second'),%s) RETURNING id", (payload.idempotency_key, payload.source_reference, payload.ttl_seconds, actor)).fetchone()[0]
        for line in sorted(payload.lines, key=lambda item: item.sku):
            item = db.execute(f"SELECT id,on_hand,reserved,damaged FROM {self.schema}.stock_items WHERE sku=%s FOR UPDATE", (line.sku,)).fetchone()
            if not item: raise InventoryNotFound(f"Inventory SKU {line.sku} not found")
            batches = db.execute(
                f"SELECT id,on_hand,reserved,status,expires_on FROM {self.schema}.batches "
                "WHERE stock_item_id=%s ORDER BY expires_on ASC NULLS LAST,created_at,id FOR UPDATE",
                (item[0],),
            ).fetchall()
            batch_total = sum(batch[1] for batch in batches)
            batch_reserved = sum(batch[2] for batch in batches)
            unbatched_reserved = max(0, item[2] - batch_reserved)
            unbatched_available = max(
                0, item[1] - batch_total - unbatched_reserved - item[3]
            )
            eligible = [
                batch
                for batch in batches
                if batch[3] == "AVAILABLE"
                and (batch[4] is None or batch[4] >= date.today())
            ]
            batch_available = sum(batch[1] - batch[2] for batch in eligible)
            if unbatched_available + batch_available < line.quantity:
                raise ReplacementUnavailable(f"Insufficient sellable stock for SKU {line.sku}")
            db.execute(f"UPDATE {self.schema}.stock_items SET reserved=reserved+%s,version=version+1,updated_at=now() WHERE id=%s", (line.quantity, item[0]))
            db.execute(f"INSERT INTO {self.schema}.reservation_lines(reservation_id,stock_item_id,quantity) VALUES (%s,%s,%s)", (reservation_id, item[0], line.quantity))
            remaining = line.quantity
            for batch in eligible:
                allocated = min(remaining, batch[1] - batch[2])
                if allocated <= 0:
                    continue
                db.execute(
                    f"UPDATE {self.schema}.batches SET reserved=reserved+%s,updated_at=now() WHERE id=%s",
                    (allocated, batch[0]),
                )
                db.execute(
                    f"INSERT INTO {self.schema}.reservation_allocations"
                    "(reservation_id,stock_item_id,batch_id,quantity) VALUES (%s,%s,%s,%s)",
                    (reservation_id, item[0], batch[0], allocated),
                )
                remaining -= allocated
                if remaining == 0:
                    break
        return reservation_id

    def get_reservation(self, reservation_id: UUID):
        with connect(self.settings) as db:
            reservation = db.execute(f"SELECT id,idempotency_key,source_reference,status,expires_at,actor_subject FROM {self.schema}.reservations WHERE id=%s", (reservation_id,), row_factory=dict_row).fetchone()
            if not reservation: raise InventoryNotFound("Reservation not found")
            reservation["lines"] = db.execute(f"SELECT rl.stock_item_id,s.sku,rl.quantity FROM {self.schema}.reservation_lines rl JOIN {self.schema}.stock_items s ON s.id=rl.stock_item_id WHERE rl.reservation_id=%s ORDER BY s.sku", (reservation_id,), row_factory=dict_row).fetchall()
            reservation["allocations"] = db.execute(
                f"SELECT a.stock_item_id,a.batch_id,b.lot_number,b.expires_on,a.quantity "
                f"FROM {self.schema}.reservation_allocations a JOIN {self.schema}.batches b ON b.id=a.batch_id "
                "WHERE a.reservation_id=%s ORDER BY b.expires_on ASC NULLS LAST,b.created_at,b.id",
                (reservation_id,),
                row_factory=dict_row,
            ).fetchall()
            return reservation

    def transition_reservation(self, reservation_id: UUID, target: str, actor: str):
        with connect(self.settings) as db:
            self._expire(db)
            self._transition(db, reservation_id, target, actor)
        return self.get_reservation(reservation_id)

    def _transition(self, db, reservation_id, target, actor):
        reservation = db.execute(f"SELECT status FROM {self.schema}.reservations WHERE id=%s FOR UPDATE", (reservation_id,)).fetchone()
        if not reservation: raise InventoryNotFound("Reservation not found")
        if reservation[0] == target: return
        if reservation[0] != "ACTIVE": raise InventoryConflict(f"Reservation is already {reservation[0].lower()}")
        lines = db.execute(f"SELECT stock_item_id,quantity FROM {self.schema}.reservation_lines WHERE reservation_id=%s ORDER BY stock_item_id FOR UPDATE", (reservation_id,)).fetchall()
        allocations = db.execute(
            f"SELECT batch_id,quantity FROM {self.schema}.reservation_allocations "
            "WHERE reservation_id=%s ORDER BY batch_id FOR UPDATE",
            (reservation_id,),
        ).fetchall()
        for batch_id, quantity in allocations:
            if target == "COMMITTED":
                db.execute(
                    f"UPDATE {self.schema}.batches SET on_hand=on_hand-%s,reserved=reserved-%s,"
                    "updated_at=now() WHERE id=%s",
                    (quantity, quantity, batch_id),
                )
            else:
                db.execute(
                    f"UPDATE {self.schema}.batches SET reserved=reserved-%s,updated_at=now() WHERE id=%s",
                    (quantity, batch_id),
                )
        for stock_item_id, quantity in lines:
            if target == "COMMITTED":
                db.execute(f"UPDATE {self.schema}.stock_items SET on_hand=on_hand-%s,reserved=reserved-%s,version=version+1,updated_at=now() WHERE id=%s", (quantity, quantity, stock_item_id))
                db.execute(f"INSERT INTO {self.schema}.stock_movements(stock_item_id,movement_type,quantity_delta,reason,source_reference,actor_subject,idempotency_key) VALUES (%s,'RESERVATION_COMMIT',%s,'Committed reservation',%s,%s,%s)", (stock_item_id, -quantity, str(reservation_id), actor, f"commit:{reservation_id}:{stock_item_id}"))
            else:
                db.execute(f"UPDATE {self.schema}.stock_items SET reserved=reserved-%s,version=version+1,updated_at=now() WHERE id=%s", (quantity, stock_item_id))
        db.execute(f"UPDATE {self.schema}.reservations SET status=%s,updated_at=now() WHERE id=%s", (target, reservation_id))

    def cancel_checkout(self, checkout_id: UUID) -> None:
        reference = f"checkout:{checkout_id}"
        with connect(self.settings) as db:
            row = db.execute(
                f"SELECT id,status FROM {self.schema}.reservations WHERE idempotency_key=%s "
                "AND source_reference=%s AND actor_subject='checkout' FOR UPDATE",
                (reference, reference),
            ).fetchone()
            if not row:
                raise InventoryNotFound("Checkout reservation not found")
            reservation_id, status = row
            if status in ("RELEASED", "EXPIRED"):
                return
            if status not in ("ACTIVE", "COMMITTED"):
                raise InventoryConflict("Unexpected reservation state")
            # Lock in the same order as commit. Never reallocate batches or change their hold status.
            committed = status == "COMMITTED"
            change = "on_hand=on_hand+%s" if committed else "reserved=reserved-%s"
            batches = db.execute(
                f"SELECT batch_id,quantity FROM {self.schema}.reservation_allocations "
                "WHERE reservation_id=%s ORDER BY batch_id FOR UPDATE", (reservation_id,),
            ).fetchall()
            lines = db.execute(
                f"SELECT stock_item_id,quantity FROM {self.schema}.reservation_lines "
                "WHERE reservation_id=%s ORDER BY stock_item_id FOR UPDATE", (reservation_id,),
            ).fetchall()
            for batch, quantity in batches:
                db.execute(f"UPDATE {self.schema}.batches SET {change},updated_at=now() WHERE id=%s",
                           (quantity, batch))
            for stock, quantity in lines:
                db.execute(f"UPDATE {self.schema}.stock_items SET {change},version=version+1,"
                           "updated_at=now() WHERE id=%s", (quantity, stock))
                if committed:
                    db.execute(
                        f"INSERT INTO {self.schema}.stock_movements(stock_item_id,movement_type,"
                        "quantity_delta,reason,source_reference,actor_subject,idempotency_key) "
                        "VALUES (%s,'ORDER_CANCEL',%s,'Cancelled before dispatch',%s,'orders',%s)",
                        (stock, quantity, str(reservation_id), f"cancel:{reservation_id}:{stock}"),
                    )
            db.execute(f"UPDATE {self.schema}.reservations SET status='RELEASED',updated_at=now() "
                       "WHERE id=%s", (reservation_id,))
            db.commit()

    def process_return(self, checkout_id, item):
        reference = f"checkout:{checkout_id}"
        with connect(self.settings) as db:
            actor = "checkout"
            if item.replacement_shipment:
                if item.replace or item.refund or not item.restock:
                    raise InventoryConflict("Invalid replacement shipment action")
                parent = db.execute(
                    f"SELECT r.id,s.id FROM {self.schema}.reservations r "
                    f"JOIN {self.schema}.reservation_lines l ON l.reservation_id=r.id "
                    f"JOIN {self.schema}.stock_items s ON s.id=l.stock_item_id "
                    "WHERE r.idempotency_key=%s AND r.source_reference=%s AND r.status='COMMITTED' "
                    "AND r.actor_subject='checkout' AND s.product_id=%s AND s.sku=%s",
                    (reference, reference, item.product_id, item.sku),
                ).fetchone()
                if not parent:
                    raise InventoryConflict("Original checkout unavailable")
                reference = f"return:{parent[0]}:{parent[1]}"
                actor = "replacement"
            original = db.execute(
                f"SELECT r.id,s.id,l.quantity,s.tracking_mode FROM {self.schema}.reservations r "
                f"JOIN {self.schema}.reservation_lines l ON l.reservation_id=r.id "
                f"JOIN {self.schema}.stock_items s ON s.id=l.stock_item_id "
                "WHERE r.idempotency_key=%s AND r.source_reference=%s AND r.status='COMMITTED' "
                "AND r.actor_subject=%s AND s.product_id=%s AND s.sku=%s FOR UPDATE OF r,s",
                (reference, reference, actor, item.product_id, item.sku),
            ).fetchone()
            if not original or original[2] != item.quantity:
                raise InventoryConflict("Original stock allocation does not match")
            reservation, stock, quantity, mode = original
            key = f"return:{reservation}:{stock}"
            # Both decisions hold the same original line lock, even after a lost HTTP response.
            if item.replace or item.refund:
                converted = db.execute(
                    f"SELECT 1 FROM {self.schema}.refund_conversions WHERE reservation_id=%s AND stock_item_id=%s",
                    (reservation, stock),
                ).fetchone()
                if converted:
                    if item.replace:
                        raise InventoryConflict("Refund already requested")
                    return
                previous = db.execute(
                    f"SELECT status,actor_subject FROM {self.schema}.reservations WHERE idempotency_key=%s",
                    (key,),
                ).fetchone()
                if previous:
                    if item.refund or previous != ("COMMITTED", "replacement"):
                        raise InventoryConflict("Conflicting replacement reservation")
                    return
                if item.refund:
                    db.execute(f"INSERT INTO {self.schema}.refund_conversions(reservation_id,stock_item_id) "
                               "VALUES (%s,%s)", (reservation, stock))
            if item.replace:
                payload = ReservationCreate(idempotency_key=key, source_reference=key,
                                            lines=[{"sku": item.sku, "quantity": quantity}])
                replacement = self._reserve(db, payload, "replacement")
                self._transition(db, replacement, "COMMITTED", "replacement")
            if not item.restock:
                return
            if db.execute(f"SELECT 1 FROM {self.schema}.stock_movements WHERE idempotency_key=%s",
                          (key,)).fetchone():
                return
            batches = db.execute(
                f"SELECT batch_id,quantity FROM {self.schema}.reservation_allocations "
                "WHERE reservation_id=%s AND stock_item_id=%s ORDER BY batch_id", (reservation, stock),
            ).fetchall()
            if mode == "BATCH_EXPIRY" and sum(count for _, count in batches) != quantity:
                raise InventoryConflict("Missing original batch allocation")
            for batch, count in batches:
                if not db.execute(
                    f"UPDATE {self.schema}.batches SET on_hand=on_hand+%s,updated_at=now() "
                    "WHERE id=%s AND stock_item_id=%s AND status='AVAILABLE' "
                    "AND (expires_on IS NULL OR expires_on>=CURRENT_DATE)", (count, batch, stock),
                ).rowcount:
                    raise InventoryConflict("Original batch unavailable")
            db.execute(f"UPDATE {self.schema}.stock_items SET on_hand=on_hand+%s,version=version+1,"
                       "updated_at=now() WHERE id=%s", (quantity, stock))
            db.execute(
                f"INSERT INTO {self.schema}.stock_movements(stock_item_id,movement_type,quantity_delta,"
                "reason,source_reference,actor_subject,idempotency_key) "
                "VALUES (%s,'RETURN',%s,'Inspected general product',%s,'orders',%s)",
                (stock, quantity, reference, key),
            )
