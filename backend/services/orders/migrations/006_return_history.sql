CREATE TABLE IF NOT EXISTS {schema}.return_history (
    order_id uuid NOT NULL,
    sku text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('return','replacement')),
    stage text NOT NULL CHECK (stage IN ('APPROVED','REJECTED','PICKED_UP','RECEIVED','INSPECTED','COMPLETED')),
    disposition text CHECK (disposition IN ('HOLD','RESTOCK')),
    replacement_id uuid UNIQUE REFERENCES {schema}.orders(id),
    reason varchar(400),
    staff_id uuid NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    sequence bigint GENERATED ALWAYS AS IDENTITY,
    PRIMARY KEY (order_id, sku, stage),
    FOREIGN KEY (order_id, sku, kind) REFERENCES {schema}.customer_requests(order_id, sku, kind),
    CHECK ((stage IN ('INSPECTED','COMPLETED')) = (disposition IS NOT NULL)),
    CHECK ((stage='COMPLETED' AND kind='replacement') = (replacement_id IS NOT NULL)),
    CHECK (stage <> 'REJECTED' OR NULLIF(btrim(reason),'') IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS return_latest ON {schema}.return_history(order_id, sku, sequence DESC);
GRANT SELECT, INSERT ON {schema}.return_history TO {runtime_role};
