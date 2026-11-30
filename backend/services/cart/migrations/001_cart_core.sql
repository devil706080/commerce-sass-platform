CREATE TABLE IF NOT EXISTS {schema}.cart_schema_migrations (
    version integer PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS {schema}.carts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    status varchar(16) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','MERGED','CONVERTED','ABANDONED')),
    owner_type varchar(16) NOT NULL CHECK (owner_type IN ('GUEST','CUSTOMER')),
    guest_token_hash char(64),
    customer_subject varchar(255),
    merged_into_cart_id uuid REFERENCES {schema}.carts(id),
    currency char(3) NOT NULL DEFAULT 'INR',
    version integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((owner_type='GUEST' AND guest_token_hash IS NOT NULL AND customer_subject IS NULL)
        OR (owner_type='CUSTOMER' AND guest_token_hash IS NULL AND customer_subject IS NOT NULL))
);

CREATE UNIQUE INDEX IF NOT EXISTS carts_active_customer_idx
ON {schema}.carts(customer_subject) WHERE status='ACTIVE' AND owner_type='CUSTOMER';

CREATE TABLE IF NOT EXISTS {schema}.cart_lines (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cart_id uuid NOT NULL REFERENCES {schema}.carts(id) ON DELETE CASCADE,
    product_id uuid NOT NULL,
    variant_id uuid,
    sku varchar(100) NOT NULL,
    product_name varchar(255) NOT NULL,
    quantity integer NOT NULL CHECK (quantity BETWEEN 1 AND 1000),
    estimated_unit_price_cents integer NOT NULL CHECK (estimated_unit_price_cents >= 0),
    available_quantity integer NOT NULL CHECK (available_quantity >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS cart_lines_product_variant_idx
ON {schema}.cart_lines(cart_id, product_id, COALESCE(variant_id, '00000000-0000-0000-0000-000000000000'::uuid));

CREATE TABLE IF NOT EXISTS {schema}.cart_idempotency (
    cart_id uuid NOT NULL REFERENCES {schema}.carts(id) ON DELETE CASCADE,
    operation varchar(32) NOT NULL,
    idempotency_key varchar(160) NOT NULL,
    request_hash char(64) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (cart_id, operation, idempotency_key)
);

REVOKE ALL ON ALL TABLES IN SCHEMA {schema} FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE, DELETE ON {schema}.carts, {schema}.cart_lines, {schema}.cart_idempotency TO {runtime_role};
GRANT SELECT ON {schema}.cart_schema_migrations TO {runtime_role};
ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} REVOKE ALL ON TABLES FROM PUBLIC;
INSERT INTO {schema}.cart_schema_migrations(version) VALUES (1) ON CONFLICT DO NOTHING;
