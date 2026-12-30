CREATE TABLE IF NOT EXISTS {schema}.refund_conversions (
    reservation_id uuid NOT NULL,
    stock_item_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (reservation_id, stock_item_id),
    FOREIGN KEY (reservation_id, stock_item_id)
        REFERENCES {schema}.reservation_lines(reservation_id, stock_item_id)
);
GRANT SELECT, INSERT ON {schema}.refund_conversions TO {runtime_role};
INSERT INTO {schema}.inventory_schema_migrations(version)
VALUES (5) ON CONFLICT (version) DO NOTHING;
