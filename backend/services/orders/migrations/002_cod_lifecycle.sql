ALTER TABLE {schema}.orders DROP CONSTRAINT IF EXISTS orders_status_check;
ALTER TABLE {schema}.orders ADD CONSTRAINT orders_status_check
    CHECK (status IN ('PENDING_PAYMENT', 'CONFIRMED', 'PACKED', 'OUT_FOR_DELIVERY', 'DELIVERED'));

ALTER TABLE {schema}.orders ADD COLUMN IF NOT EXISTS cash_collected_at timestamptz;
ALTER TABLE {schema}.orders DROP CONSTRAINT IF EXISTS orders_cash_collection_check;
ALTER TABLE {schema}.orders ADD CONSTRAINT orders_cash_collection_check
    CHECK (cash_collected_at IS NULL OR (status = 'DELIVERED' AND (snapshot->>'payment_method' = 'COD') IS TRUE));

CREATE INDEX IF NOT EXISTS orders_created_cursor ON {schema}.orders (created_at DESC, id DESC);
GRANT UPDATE (status, cash_collected_at) ON {schema}.orders TO {runtime_role};
