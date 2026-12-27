ALTER TABLE {schema}.products
    ADD COLUMN IF NOT EXISTS product_type text,
    ADD COLUMN IF NOT EXISTS ingredients jsonb,
    ADD COLUMN IF NOT EXISTS delivery_days smallint CHECK (delivery_days BETWEEN 1 AND 365),
    ADD COLUMN IF NOT EXISTS recommendation_url varchar(2048);

-- Existing labels remain intact until staff confirm the individual strengths.
UPDATE {schema}.products SET product_type = CASE
    WHEN prescription_required OR COALESCE(trim(dosage_form), '') <> ''
        OR COALESCE(trim(composition), '') <> '' OR COALESCE(trim(strength), '') <> ''
    THEN 'medicine' ELSE 'general' END
WHERE product_type IS NULL;
ALTER TABLE {schema}.products ALTER COLUMN product_type SET NOT NULL;

-- Do not choose or discard legacy assignments if a tenant needs manual reconciliation.
CREATE UNIQUE INDEX IF NOT EXISTS product_single_category
    ON {schema}.product_categories(product_id);
DO $migration$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conname = 'product_requires_category'
                   AND conrelid = '{schema}.products'::regclass) THEN
        ALTER TABLE {schema}.products ADD CONSTRAINT product_requires_category
            FOREIGN KEY (id) REFERENCES {schema}.product_categories(product_id)
            DEFERRABLE INITIALLY DEFERRED;
    END IF;
END
$migration$;
