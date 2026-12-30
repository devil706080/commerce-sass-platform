ALTER TABLE {schema}.orders DROP CONSTRAINT IF EXISTS orders_status_check;
ALTER TABLE {schema}.orders ADD CONSTRAINT orders_status_check CHECK (
    status IN ('PENDING_PAYMENT','CONFIRMED','PACKED','OUT_FOR_DELIVERY','DELIVERED','CANCEL_PENDING','CANCELLED')
);
ALTER TABLE {schema}.orders
    ADD COLUMN IF NOT EXISTS cancellation_reason varchar(80),
    ADD COLUMN IF NOT EXISTS cancellation_actor varchar(12),
    ADD COLUMN IF NOT EXISTS cancellation_subject varchar(255),
    ADD COLUMN IF NOT EXISTS cancellation_requested_at timestamptz,
    ADD COLUMN IF NOT EXISTS cancelled_at timestamptz;
CREATE INDEX IF NOT EXISTS order_requests_order ON {schema}.order_requests(order_id);
GRANT UPDATE (cancellation_reason,cancellation_actor,cancellation_subject,cancellation_requested_at,cancelled_at)
    ON {schema}.orders TO {runtime_role};
