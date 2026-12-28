CREATE TABLE IF NOT EXISTS {schema}.index_state (
    tenant_id uuid PRIMARY KEY,
    revision bigint NOT NULL,
    indexed_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS {schema}.documents (
    tenant_id uuid NOT NULL REFERENCES {schema}.index_state,
    product_id uuid NOT NULL,
    name text NOT NULL,
    sku text NOT NULL,
    manufacturer text NOT NULL,
    category text NOT NULL,
    dosage_form text NOT NULL,
    pack_size text NOT NULL,
    ingredients text NOT NULL,
    terms tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('simple', name), 'A') ||
        setweight(to_tsvector('simple', ingredients), 'B') ||
        setweight(to_tsvector('simple', manufacturer || ' ' || sku), 'C') ||
        setweight(to_tsvector('simple', dosage_form || ' ' || pack_size), 'D')
    ) STORED,
    PRIMARY KEY (tenant_id, product_id)
);

CREATE INDEX IF NOT EXISTS documents_terms ON {schema}.documents USING gin (terms);
CREATE INDEX IF NOT EXISTS documents_sku ON {schema}.documents (tenant_id, lower(sku));
CREATE INDEX IF NOT EXISTS documents_category ON {schema}.documents (tenant_id, category);
CREATE INDEX IF NOT EXISTS documents_maker ON {schema}.documents (tenant_id, lower(manufacturer));
CREATE INDEX IF NOT EXISTS documents_form ON {schema}.documents (tenant_id, lower(dosage_form));
GRANT USAGE ON SCHEMA {schema} TO {runtime};
GRANT SELECT ON {schema}.documents, {schema}.index_state TO {runtime};
