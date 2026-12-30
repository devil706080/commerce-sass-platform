CREATE TABLE IF NOT EXISTS {schema}.cod_refunds (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id uuid NOT NULL REFERENCES {schema}.orders(id),
    sku text NOT NULL,
    amount_minor bigint NOT NULL CHECK (amount_minor > 0),
    currency text NOT NULL CHECK (currency ~ '^[A-Z][A-Z][A-Z]$'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (order_id, sku)
);
CREATE INDEX IF NOT EXISTS refund_queue ON {schema}.cod_refunds(created_at DESC,id DESC);

CREATE TABLE IF NOT EXISTS {schema}.refund_events (
    refund_id uuid NOT NULL REFERENCES {schema}.cod_refunds(id),
    sequence bigint GENERATED ALWAYS AS IDENTITY,
    stage text NOT NULL CHECK (stage IN ('APPROVED','REJECTED','PROCESSING','COMPLETED')),
    staff_id uuid NOT NULL,
    reason varchar(400),
    reference varchar(80),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (refund_id,stage),
    CHECK ((stage='REJECTED') = (reason IS NOT NULL)),
    CHECK ((stage='COMPLETED') = (reference IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS refund_reference ON {schema}.refund_events(lower(reference))
    WHERE reference IS NOT NULL;

-- The same eligibility rule covers historical returns and cash recorded after inspection.
CREATE OR REPLACE VIEW {schema}.eligible_cod_refunds AS
SELECT order_id,sku,amount_minor,currency FROM (
    SELECT o.id order_id,h.sku,o.snapshot->>'currency' currency,
           (o.snapshot->>'total_minor')::bigint collected,
           (line->>'quantity')::bigint * (line->>'unit_price_minor')::bigint
               + (line->>'tax_minor')::bigint amount_minor,
           count(*) OVER (PARTITION BY o.id,h.sku) matches,
           sum((line->>'quantity')::bigint * (line->>'unit_price_minor')::bigint
               + (line->>'tax_minor')::bigint) OVER (PARTITION BY o.id) claimed
    FROM {schema}.orders o JOIN {schema}.return_history h ON h.order_id=o.id
    CROSS JOIN LATERAL jsonb_array_elements(o.snapshot->'lines') line
    WHERE o.status='DELIVERED' AND o.cash_collected_at IS NOT NULL
      AND o.snapshot->>'payment_method'='COD' AND line->>'sku'=h.sku
      AND ((h.kind='return' AND h.stage='COMPLETED')
        OR (h.kind='replacement' AND h.stage='REFUND_REQUESTED'))
) eligible WHERE matches=1 AND amount_minor>0 AND claimed<=collected AND currency IS NOT NULL;

INSERT INTO {schema}.cod_refunds(order_id,sku,amount_minor,currency)
SELECT * FROM {schema}.eligible_cod_refunds ON CONFLICT (order_id,sku) DO NOTHING;
GRANT SELECT ON {schema}.eligible_cod_refunds TO {runtime_role};
GRANT SELECT,INSERT ON {schema}.cod_refunds,{schema}.refund_events TO {runtime_role};
