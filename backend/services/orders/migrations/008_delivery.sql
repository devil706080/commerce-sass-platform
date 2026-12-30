ALTER TABLE {schema}.orders DROP CONSTRAINT IF EXISTS orders_status_check;
ALTER TABLE {schema}.orders ADD CONSTRAINT orders_status_check CHECK (
    status IN ('PENDING_PAYMENT','CONFIRMED','PACKED','OUT_FOR_DELIVERY','DELIVERED',
               'CANCEL_PENDING','CANCELLED','DELIVERY_FAILED','RTO_IN_TRANSIT','RTO_RECEIVED','RTO_COMPLETED')
);
ALTER TABLE {schema}.orders ADD COLUMN IF NOT EXISTS delivery_attempt smallint NOT NULL DEFAULT 1
    CHECK (delivery_attempt BETWEEN 1 AND 10);
GRANT UPDATE (delivery_attempt) ON {schema}.orders TO {runtime_role};

CREATE TABLE IF NOT EXISTS {schema}.delivery_policy (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    max_attempts smallint NOT NULL CHECK(max_attempts BETWEEN 1 AND 10)
);
INSERT INTO {schema}.delivery_policy(max_attempts) VALUES (3) ON CONFLICT DO NOTHING;
GRANT SELECT, UPDATE(max_attempts) ON {schema}.delivery_policy TO {runtime_role};

CREATE TABLE IF NOT EXISTS {schema}.delivery_history (
    order_id uuid NOT NULL REFERENCES {schema}.orders(id),
    attempt smallint NOT NULL CHECK(attempt BETWEEN 1 AND 10),
    action text NOT NULL CHECK(action IN ('FAIL','RETRY','RETURN','RECEIVE','INSPECT','COMPLETE')),
    reason varchar(80),
    sku varchar(100) NOT NULL DEFAULT '',
    disposition text CHECK(disposition IN ('HOLD','RESTOCK')),
    staff_id uuid NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(order_id,attempt,action,sku),
    CHECK ((action='FAIL') = (reason IS NOT NULL)),
    CHECK ((action='INSPECT') = (sku<>'' AND disposition IS NOT NULL))
);
GRANT SELECT, INSERT ON {schema}.delivery_history TO {runtime_role};
