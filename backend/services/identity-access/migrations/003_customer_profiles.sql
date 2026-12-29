ALTER TABLE {schema}.customer_memberships
    ADD COLUMN IF NOT EXISTS customer_id uuid NOT NULL DEFAULT gen_random_uuid(),
    ADD COLUMN IF NOT EXISTS display_name varchar(150),
    ADD COLUMN IF NOT EXISTS phone varchar(16);
CREATE UNIQUE INDEX IF NOT EXISTS customer_membership_id
    ON {schema}.customer_memberships(customer_id);

CREATE TABLE IF NOT EXISTS {schema}.customer_addresses (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id uuid NOT NULL REFERENCES {schema}.customer_memberships(customer_id),
    label text NOT NULL CHECK (label IN ('Home','Work','Other')),
    address jsonb NOT NULL CHECK (jsonb_typeof(address)='object'),
    is_default boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS customer_address_owner
    ON {schema}.customer_addresses(customer_id, created_at, id);
CREATE UNIQUE INDEX IF NOT EXISTS one_default_address
    ON {schema}.customer_addresses(customer_id) WHERE is_default;

REVOKE ALL ON {schema}.customer_addresses FROM PUBLIC;
GRANT UPDATE (display_name, phone) ON {schema}.customer_memberships TO {runtime_role};
GRANT SELECT, INSERT, UPDATE (label, address, is_default), DELETE
    ON {schema}.customer_addresses TO {runtime_role};
INSERT INTO {schema}.identity_schema_migrations(version) VALUES (3) ON CONFLICT DO NOTHING;
