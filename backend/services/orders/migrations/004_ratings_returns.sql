ALTER TABLE {schema}.customer_requests ADD COLUMN IF NOT EXISTS rating smallint CHECK (rating BETWEEN 1 AND 5);
ALTER TABLE {schema}.customer_requests ADD COLUMN IF NOT EXISTS product_id uuid;
CREATE INDEX IF NOT EXISTS product_reviews_by_date ON {schema}.customer_requests(product_id,created_at DESC)
 WHERE kind='product_review' AND rating IS NOT NULL;
CREATE INDEX IF NOT EXISTS product_reviews_by_rating ON {schema}.customer_requests(product_id,rating,created_at DESC)
 WHERE kind='product_review' AND rating IS NOT NULL;
CREATE TABLE IF NOT EXISTS {schema}.product_return_policy (
 product_id uuid PRIMARY KEY, return_days integer NOT NULL CHECK(return_days BETWEEN 0 AND 365)
);
GRANT SELECT,INSERT,UPDATE ON {schema}.product_return_policy TO {runtime_role};
ALTER TABLE {schema}.orders ADD COLUMN IF NOT EXISTS delivered_at timestamptz;
ALTER TABLE {schema}.orders ADD COLUMN IF NOT EXISTS return_deadlines jsonb;
GRANT UPDATE(delivered_at,return_deadlines) ON {schema}.orders TO {runtime_role};
