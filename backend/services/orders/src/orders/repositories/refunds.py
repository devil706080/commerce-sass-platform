from orders.repositories.postgres import OrderRepository


class RefundRepository(OrderRepository):
    def page(self, staff, cursor, start, end, stage, limit):
        return self.execute(
            """
            SELECT f.id,f.order_id,f.created_at,f.sku,f.currency,f.amount_minor,
                   o.snapshot->'delivery_address'->>'recipient' recipient,
                   line->>'name' product,(line->>'quantity')::int quantity,
                   coalesce(e.stage,'PENDING') stage,e.reason,e.reference,e.recorded_at,
                   coalesce(e.staff_id=%s,false) AS mine
            FROM {schema}.cod_refunds f JOIN {schema}.orders o ON o.id=f.order_id
            LEFT JOIN LATERAL (
                SELECT stage,staff_id,reason,reference,recorded_at FROM {schema}.refund_events
                WHERE refund_id=f.id ORDER BY sequence DESC LIMIT 1
            ) e ON true
            CROSS JOIN LATERAL jsonb_array_elements(o.snapshot->'lines') line
            WHERE line->>'sku'=f.sku AND (%s::uuid IS NULL OR (f.created_at,f.id) <
                (SELECT created_at,id FROM {schema}.cod_refunds WHERE id=%s))
              AND (%s::timestamptz IS NULL OR f.created_at >= %s)
              AND (%s::timestamptz IS NULL OR f.created_at < %s)
              AND (%s::text IS NULL OR coalesce(e.stage,'PENDING')=%s)
            ORDER BY f.created_at DESC,f.id DESC LIMIT %s
            """, (staff, cursor, cursor, start, start, end, end, stage, stage, limit),
        ).fetchall()

    def lock_current(self, refund_id):
        # Serialize decisions with each other and with updates to the source order.
        if not self.execute(
            "SELECT o.id FROM {schema}.orders o JOIN {schema}.cod_refunds f ON f.order_id=o.id "
            "WHERE f.id=%s FOR UPDATE OF o", (refund_id,),
        ).fetchone():
            raise LookupError
        return self.execute(
            "SELECT stage,staff_id,reason,reference FROM {schema}.refund_events "
            "WHERE refund_id=%s ORDER BY sequence DESC LIMIT 1", (refund_id,),
        ).fetchone()

    def record(self, refund_id, staff, change):
        self.execute(
            "INSERT INTO {schema}.refund_events(refund_id,staff_id,stage,reason,reference) "
            "VALUES (%s,%s,%s,%s,%s)",
            (refund_id, staff, change.stage, change.reason, change.reference),
        )
        order = self.execute(
            "SELECT order_id FROM {schema}.cod_refunds WHERE id=%s", (refund_id,),
        ).fetchone()
        self.emit(order["order_id"], f"refund.{change.stage.lower()}.v1", str(refund_id))
