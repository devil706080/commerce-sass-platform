CREATE TABLE IF NOT EXISTS {schema}.customer_memberships (
    issuer text NOT NULL,
    subject text NOT NULL,
    email varchar(320) NOT NULL,
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'REVOKED')),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (issuer, subject)
);

REVOKE ALL ON {schema}.customer_memberships FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE (status) ON {schema}.customer_memberships TO {runtime_role};
INSERT INTO {schema}.identity_schema_migrations(version) VALUES (2) ON CONFLICT DO NOTHING;
