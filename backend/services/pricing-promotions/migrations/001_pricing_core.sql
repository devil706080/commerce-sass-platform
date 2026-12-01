CREATE TABLE IF NOT EXISTS {schema}.pricing_schema_migrations (
    version integer PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS {schema}.price_schedules (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id uuid NOT NULL,
    variant_id uuid,
    currency char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    mrp_minor bigint NOT NULL CHECK (mrp_minor >= 0),
    selling_price_minor bigint NOT NULL CHECK (
        selling_price_minor >= 0 AND selling_price_minor <= mrp_minor
    ),
    valid_from timestamptz NOT NULL,
    valid_until timestamptz,
    idempotency_key varchar(160) NOT NULL UNIQUE,
    request_hash char(64) NOT NULL,
    created_by_subject varchar(255) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (valid_until IS NULL OR valid_until > valid_from)
);

CREATE INDEX IF NOT EXISTS price_schedules_lookup_idx
ON {schema}.price_schedules(product_id, variant_id, currency, valid_from DESC);

CREATE TABLE IF NOT EXISTS {schema}.price_quotes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idempotency_key varchar(160) NOT NULL UNIQUE,
    request_hash char(64) NOT NULL,
    currency char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    subtotal_mrp_minor bigint NOT NULL CHECK (subtotal_mrp_minor >= 0),
    discount_minor bigint NOT NULL CHECK (discount_minor >= 0),
    total_minor bigint NOT NULL CHECK (total_minor >= 0),
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (total_minor + discount_minor = subtotal_mrp_minor),
    CHECK (expires_at > created_at)
);

CREATE TABLE IF NOT EXISTS {schema}.price_quote_lines (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    quote_id uuid NOT NULL REFERENCES {schema}.price_quotes(id) ON DELETE CASCADE,
    product_id uuid NOT NULL,
    variant_id uuid,
    quantity integer NOT NULL CHECK (quantity BETWEEN 1 AND 1000),
    unit_mrp_minor bigint NOT NULL CHECK (unit_mrp_minor >= 0),
    unit_selling_price_minor bigint NOT NULL CHECK (
        unit_selling_price_minor >= 0 AND unit_selling_price_minor <= unit_mrp_minor
    ),
    line_mrp_minor bigint NOT NULL CHECK (line_mrp_minor >= 0),
    line_discount_minor bigint NOT NULL CHECK (line_discount_minor >= 0),
    line_total_minor bigint NOT NULL CHECK (line_total_minor >= 0),
    CHECK (line_total_minor + line_discount_minor = line_mrp_minor)
);

REVOKE ALL ON ALL TABLES IN SCHEMA {schema} FROM PUBLIC;
GRANT SELECT, INSERT ON {schema}.price_schedules, {schema}.price_quotes,
    {schema}.price_quote_lines TO {runtime_role};
GRANT SELECT ON {schema}.pricing_schema_migrations TO {runtime_role};
ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} REVOKE ALL ON TABLES FROM PUBLIC;
INSERT INTO {schema}.pricing_schema_migrations(version) VALUES (1) ON CONFLICT DO NOTHING;
