ALTER TABLE {schema}.customer_memberships
    ADD COLUMN IF NOT EXISTS sign_in_method text NOT NULL DEFAULT 'email'
    CHECK (sign_in_method IN ('email','google'));
CREATE INDEX IF NOT EXISTS customer_sign_in_email
    ON {schema}.customer_memberships (issuer, lower(email));
INSERT INTO {schema}.identity_schema_migrations(version) VALUES (4) ON CONFLICT DO NOTHING;
