ALTER TABLE {schema}.price_schedules
    ADD COLUMN IF NOT EXISTS price_kind text NOT NULL DEFAULT 'LEGACY'
        CHECK (price_kind IN ('LEGACY', 'BASE', 'OFFER')),
    ADD COLUMN IF NOT EXISTS offer_label varchar(60);

CREATE TABLE IF NOT EXISTS {schema}.price_schedule_stops (
    schedule_id uuid PRIMARY KEY REFERENCES {schema}.price_schedules(id),
    stopped_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    stopped_by_subject varchar(255) NOT NULL,
    idempotency_key varchar(160) NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS price_kind_lookup_idx
ON {schema}.price_schedules(product_id, variant_id, currency, price_kind, valid_from DESC);
REVOKE ALL ON {schema}.price_schedule_stops FROM PUBLIC;
GRANT SELECT, INSERT ON {schema}.price_schedule_stops TO {runtime_role};
INSERT INTO {schema}.pricing_schema_migrations(version) VALUES (2) ON CONFLICT DO NOTHING;
