CREATE TABLE IF NOT EXISTS {schema}.orders (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    quote_id uuid NOT NULL UNIQUE,
    status text NOT NULL DEFAULT 'PENDING_PAYMENT' CHECK (status = 'PENDING_PAYMENT'),
    snapshot jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS {schema}.order_requests (
    request_key uuid PRIMARY KEY,
    order_id uuid NOT NULL REFERENCES {schema}.orders(id)
);

CREATE TABLE IF NOT EXISTS {schema}.outbox (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id uuid NOT NULL REFERENCES {schema}.orders(id),
    event_type text NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,
    UNIQUE (order_id, event_type)
);
CREATE INDEX IF NOT EXISTS orders_unpublished_events
    ON {schema}.outbox (created_at, id) WHERE published_at IS NULL;

REVOKE ALL ON {schema}.orders, {schema}.order_requests, {schema}.outbox FROM PUBLIC;
GRANT SELECT, INSERT ON {schema}.orders, {schema}.order_requests, {schema}.outbox TO {runtime_role};
