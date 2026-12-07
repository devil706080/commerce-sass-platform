CREATE TABLE IF NOT EXISTS {schema}.checkout_sessions (
    id uuid PRIMARY KEY,
    customer_subject varchar(255) NOT NULL,
    request jsonb NOT NULL,
    stage text NOT NULL DEFAULT 'STARTED' CHECK (stage IN
        ('STARTED', 'QUOTED', 'RESERVED', 'RELEASING', 'ORDER_CREATED', 'FAILED')),
    state jsonb NOT NULL DEFAULT '{{}}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

REVOKE ALL ON {schema}.checkout_sessions FROM PUBLIC;
GRANT SELECT, INSERT ON {schema}.checkout_sessions TO {runtime_role};
GRANT UPDATE (stage, state, updated_at) ON {schema}.checkout_sessions TO {runtime_role};
