-- Apply in one transaction as the tenant's Catalogue migrator.
-- Serialize revision allocation per tenant so a late commit cannot fall behind a cursor.
LOCK TABLE {schema}.products, {schema}.product_categories, {schema}.categories
    IN SHARE ROW EXCLUSIVE MODE;

CREATE TABLE IF NOT EXISTS {schema}.search_clock (
    singleton boolean PRIMARY KEY CHECK (singleton),
    revision bigint NOT NULL CHECK (revision >= 0)
);
CREATE TABLE IF NOT EXISTS {schema}.search_changes (
    product_id uuid PRIMARY KEY,
    revision bigint NOT NULL UNIQUE
);
REVOKE ALL ON {schema}.search_clock, {schema}.search_changes FROM PUBLIC, {runtime};
GRANT SELECT ON {schema}.search_changes TO {runtime};

-- Seed once, including products created before this migration.
WITH initial AS (
    INSERT INTO {schema}.search_clock SELECT true, count(*) FROM {schema}.products
    ON CONFLICT DO NOTHING RETURNING singleton
)
INSERT INTO {schema}.search_changes
SELECT p.id, row_number() OVER (ORDER BY p.id)
FROM {schema}.products p CROSS JOIN initial;

CREATE OR REPLACE FUNCTION {schema}.record_search_change()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    affected uuid[];
BEGIN
    PERFORM 1 FROM {schema}.search_clock FOR UPDATE;
    IF TG_TABLE_NAME = 'categories' THEN
        SELECT array_agg(product_id) INTO affected
        FROM {schema}.product_categories WHERE category_id = NEW.id;
    ELSIF TG_TABLE_NAME = 'products' THEN
        SELECT array_agg(id) INTO affected FROM changed;
    ELSE
        SELECT array_agg(product_id) INTO affected FROM changed;
    END IF;
    IF affected IS NULL THEN
        RETURN NULL;
    END IF;

    WITH boundary AS (
        UPDATE {schema}.search_clock SET revision = revision + cardinality(affected)
        RETURNING revision
    )
    INSERT INTO {schema}.search_changes
    SELECT item.id, revision - item.ordinality + 1
    FROM unnest(affected) WITH ORDINALITY AS item(id, ordinality) CROSS JOIN boundary
    ON CONFLICT (product_id) DO UPDATE SET revision = excluded.revision;
    RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION {schema}.record_search_change() FROM PUBLIC;

-- Transition tables let bulk writes allocate one range per statement.
CREATE OR REPLACE TRIGGER search_product_insert AFTER INSERT ON {schema}.products
REFERENCING NEW TABLE AS changed FOR EACH STATEMENT
EXECUTE FUNCTION {schema}.record_search_change();
CREATE OR REPLACE TRIGGER search_product_update AFTER UPDATE ON {schema}.products
REFERENCING NEW TABLE AS changed FOR EACH STATEMENT
EXECUTE FUNCTION {schema}.record_search_change();
CREATE OR REPLACE TRIGGER search_product_delete AFTER DELETE ON {schema}.products
REFERENCING OLD TABLE AS changed FOR EACH STATEMENT
EXECUTE FUNCTION {schema}.record_search_change();

CREATE OR REPLACE TRIGGER search_assignment_insert AFTER INSERT ON {schema}.product_categories
REFERENCING NEW TABLE AS changed FOR EACH STATEMENT
EXECUTE FUNCTION {schema}.record_search_change();
CREATE OR REPLACE TRIGGER search_assignment_update AFTER UPDATE ON {schema}.product_categories
REFERENCING NEW TABLE AS changed FOR EACH STATEMENT
EXECUTE FUNCTION {schema}.record_search_change();
CREATE OR REPLACE TRIGGER search_assignment_delete AFTER DELETE ON {schema}.product_categories
REFERENCING OLD TABLE AS changed FOR EACH STATEMENT
EXECUTE FUNCTION {schema}.record_search_change();

CREATE OR REPLACE TRIGGER search_category
AFTER UPDATE OF slug ON {schema}.categories
FOR EACH ROW WHEN (OLD.slug IS DISTINCT FROM NEW.slug)
EXECUTE FUNCTION {schema}.record_search_change();
