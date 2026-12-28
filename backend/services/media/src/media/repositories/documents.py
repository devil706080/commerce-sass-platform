from uuid import UUID

from media.repositories.postgres import TenantRepository


class DocumentRepository(TenantRepository):
    def __init__(self, settings, subject: str):
        super().__init__(settings)
        self.owner = (settings.issuer, subject)

    def record(self, document: UUID, request_id: UUID, size: int, *, submit: bool = False) -> UUID:
        with self._connect() as db:
            row = db.execute(
                f"INSERT INTO {self.schema}.private_documents "
                "(id, owner_issuer, owner_subject, request_id, byte_size) VALUES (%s,%s,%s,%s,%s) "
                "ON CONFLICT (owner_issuer, owner_subject, request_id) DO NOTHING RETURNING id",
                (document, *self.owner, request_id, size),
            ).fetchone()
            if row and submit:
                db.execute(
                    f"INSERT INTO {self.schema}.prescription_submissions (document_id) VALUES (%s)",
                    (document,),
                )
            if not row:
                row = db.execute(
                    f"SELECT id FROM {self.schema}.private_documents d "
                    f"LEFT JOIN {self.schema}.prescription_submissions s ON s.document_id=d.id "
                    "WHERE owner_issuer=%s AND owner_subject=%s AND request_id=%s "
                    "AND (s.document_id IS NOT NULL)=%s",
                    (*self.owner, request_id, submit),
                ).fetchone()
            if not row:
                raise LookupError("Document unavailable")
            return row[0]

    def require_owned(self, document: UUID) -> None:
        with self._connect() as db:
            row = db.execute(
                f"SELECT 1 FROM {self.schema}.private_documents "
                "WHERE owner_issuer=%s AND owner_subject=%s AND id=%s",
                (*self.owner, document),
            ).fetchone()
        if not row:
            raise LookupError("Document unavailable")

    def remove(self, document: UUID) -> None:
        with self._connect() as db:
            result = db.execute(
                f"DELETE FROM {self.schema}.private_documents d "
                f"WHERE NOT EXISTS (SELECT 1 FROM {self.schema}.prescription_submissions "
                "WHERE document_id=d.id) AND "
                "owner_issuer=%s AND owner_subject=%s AND id=%s",
                (*self.owner, document),
            )
            if not result.rowcount:
                raise LookupError("Document unavailable")

    def history(self, offset: int):
        with self._connect() as db:
            return db.execute(
                f"SELECT d.id,d.created_at,s.status FROM {self.schema}.private_documents d "
                f"JOIN {self.schema}.prescription_submissions s ON s.document_id=d.id "
                "WHERE owner_issuer=%s AND owner_subject=%s "
                "ORDER BY d.created_at DESC,d.id DESC LIMIT 11 OFFSET %s",
                (*self.owner, offset),
            ).fetchall()


class ReviewRepository(TenantRepository):
    def pending(self, offset: int):
        with self._connect() as db:
            return db.execute(
                f"SELECT document_id,submitted_at,status FROM {self.schema}.prescription_submissions "
                "WHERE status='PENDING' ORDER BY submitted_at,document_id LIMIT 11 OFFSET %s",
                (offset,),
            ).fetchall()

    def can_view(self, document: UUID) -> bool:
        with self._connect() as db:
            return bool(db.execute(
                f"SELECT 1 FROM {self.schema}.prescription_submissions "
                "WHERE document_id=%s AND status='PENDING'", (document,),
            ).fetchone())

    def decide(self, document: UUID, actor: UUID, status: str) -> bool:
        with self._connect() as db:
            return bool(db.execute(
                f"UPDATE {self.schema}.prescription_submissions "
                "SET status=%s,reviewed_by=%s,reviewed_at=now() "
                "WHERE document_id=%s AND status='PENDING'",
                (status, actor, document),
            ).rowcount)
