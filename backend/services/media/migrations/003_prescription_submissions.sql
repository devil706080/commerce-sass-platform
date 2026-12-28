CREATE TABLE IF NOT EXISTS {schema}.prescription_submissions (
    document_id uuid PRIMARY KEY REFERENCES {schema}.private_documents(id),
    submitted_at timestamptz NOT NULL DEFAULT now(),
    status text NOT NULL DEFAULT 'PENDING',
    reviewed_by uuid,
    reviewed_at timestamptz,
    CHECK ((status = 'PENDING' AND reviewed_by IS NULL AND reviewed_at IS NULL)
        OR (status IN ('APPROVED','REJECTED') AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS prescription_queue ON {schema}.prescription_submissions
    (status, submitted_at, document_id);
CREATE INDEX IF NOT EXISTS document_history ON {schema}.private_documents
    (owner_issuer, owner_subject, created_at DESC, id DESC);
REVOKE ALL ON {schema}.prescription_submissions FROM PUBLIC, {runtime};
GRANT SELECT, INSERT (document_id), UPDATE (status, reviewed_by, reviewed_at)
    ON {schema}.prescription_submissions TO {runtime};
