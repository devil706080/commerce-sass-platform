-- Existing events and pending orders are deliberately outside the relay.
ALTER TABLE {schema}.outbox
    ADD COLUMN IF NOT EXISTS occurrence text NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS notification_due timestamptz,
    ADD COLUMN IF NOT EXISTS notification_lease uuid,
    ADD COLUMN IF NOT EXISTS notification_attempts integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS notification_failed_at timestamptz;
CREATE UNIQUE INDEX IF NOT EXISTS order_event_occurrence
    ON {schema}.outbox(order_id,event_type,occurrence);
ALTER TABLE {schema}.outbox DROP CONSTRAINT IF EXISTS outbox_order_id_event_type_key;
CREATE INDEX IF NOT EXISTS notification_due_idx ON {schema}.outbox(notification_due,id)
    WHERE notification_due IS NOT NULL;
GRANT UPDATE(notification_due,notification_lease,notification_attempts,notification_failed_at,published_at)
    ON {schema}.outbox TO {runtime_role};
