CREATE TABLE IF NOT EXISTS {schema}.inventory_preferences (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    batch_tracking_enabled boolean NOT NULL DEFAULT false
);
INSERT INTO {schema}.inventory_preferences (batch_tracking_enabled)
SELECT EXISTS (SELECT 1 FROM {schema}.stock_items WHERE tracking_mode = 'BATCH_EXPIRY')
ON CONFLICT (singleton) DO NOTHING;
GRANT SELECT, UPDATE (batch_tracking_enabled) ON {schema}.inventory_preferences TO {runtime_role};

INSERT INTO {schema}.inventory_schema_migrations(version)
VALUES (4) ON CONFLICT (version) DO NOTHING;
