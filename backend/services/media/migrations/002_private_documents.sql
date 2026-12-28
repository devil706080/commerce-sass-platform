CREATE TABLE IF NOT EXISTS {schema}.private_documents (
    id uuid PRIMARY KEY,
    owner_issuer text NOT NULL,
    owner_subject text NOT NULL,
    request_id uuid NOT NULL,
    UNIQUE (owner_issuer, owner_subject, request_id),
    created_at timestamptz NOT NULL DEFAULT now(),
    byte_size integer NOT NULL CHECK (byte_size > 0)
);
REVOKE ALL ON {schema}.private_documents FROM PUBLIC, {runtime};
GRANT SELECT, INSERT, DELETE ON {schema}.private_documents TO {runtime};
