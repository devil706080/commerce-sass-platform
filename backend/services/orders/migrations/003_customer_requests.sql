CREATE TABLE IF NOT EXISTS {schema}.customer_requests (
    order_id uuid NOT NULL REFERENCES {schema}.orders(id),
    sku text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('return','replacement','product_review','seller_feedback','delivery_feedback')),
    message text NOT NULL CHECK (length(message) BETWEEN 1 AND 1000),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(order_id,sku,kind)
);
CREATE UNIQUE INDEX IF NOT EXISTS order_single_return_request ON {schema}.customer_requests(order_id,sku)
    WHERE kind IN ('return','replacement');
GRANT SELECT,INSERT ON {schema}.customer_requests TO {runtime_role};
