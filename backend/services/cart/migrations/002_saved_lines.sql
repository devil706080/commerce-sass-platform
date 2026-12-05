ALTER TABLE {schema}.cart_lines ADD COLUMN IF NOT EXISTS saved_for_later boolean NOT NULL DEFAULT false;
INSERT INTO {schema}.cart_schema_migrations(version) VALUES (2) ON CONFLICT DO NOTHING;
