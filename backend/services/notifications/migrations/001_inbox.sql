CREATE TABLE IF NOT EXISTS {schema}.messages (
    event_id uuid NOT NULL,
    recipient_id uuid NOT NULL,
    audience text NOT NULL CHECK (audience IN ('customer','staff')),
    event_type text NOT NULL,
    aggregate_id uuid NOT NULL,
    correlation_id uuid NOT NULL,
    causation_id uuid NOT NULL,
    occurred_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    available_at timestamptz NOT NULL DEFAULT now(),
    lease uuid,
    failures integer NOT NULL DEFAULT 0,
    delivered_at timestamptz,
    dead_at timestamptz,
    read_at timestamptz,
    PRIMARY KEY(event_id, audience, recipient_id),
    CHECK (delivered_at IS NULL OR dead_at IS NULL),
    CHECK (read_at IS NULL OR delivered_at IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS messages_due ON {schema}.messages(available_at,created_at)
    WHERE delivered_at IS NULL AND dead_at IS NULL;
CREATE INDEX IF NOT EXISTS messages_lease ON {schema}.messages(lease) WHERE lease IS NOT NULL;
CREATE INDEX IF NOT EXISTS messages_inbox ON {schema}.messages(audience,recipient_id,delivered_at DESC,event_id)
    WHERE delivered_at IS NOT NULL;
CREATE TABLE IF NOT EXISTS {schema}.attempts (
    lease uuid PRIMARY KEY,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    outcome text NOT NULL CHECK (outcome IN ('delivered','retry','expired','dead','replay')),
    batch_size int NOT NULL CHECK(batch_size>0)
);
GRANT SELECT,INSERT ON {schema}.messages,{schema}.attempts TO {runtime_role};
GRANT UPDATE (available_at,lease,failures,delivered_at,dead_at,read_at) ON {schema}.messages TO {runtime_role};
