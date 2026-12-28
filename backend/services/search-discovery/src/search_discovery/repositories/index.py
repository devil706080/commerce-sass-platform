from collections.abc import Iterable

from search_discovery.core.security import Tenant
from search_discovery.domain import ChangePage, ProductRecord
from search_discovery.repositories.database import connect


def rebuild(tenant: Tenant, revision: int, expected: int, records: Iterable[str]) -> None:
    if revision < 1 or expected < 0:
        raise ValueError("Invalid snapshot metadata")
    with connect(tenant, migration=True) as db:
        db.execute("SELECT pg_advisory_xact_lock(%s)", (tenant.id.int % (2**63),))
        # Serialize replacements. Readers see either the old or new revision, never partial data.
        result = db.execute("""
            INSERT INTO search.index_state AS previous (tenant_id, revision) VALUES (%s, %s)
            ON CONFLICT (tenant_id) DO UPDATE SET revision=excluded.revision, indexed_at=now()
            WHERE previous.revision < excluded.revision
        """, (tenant.id, revision))
        if not result.rowcount:
            return
        db.execute("DELETE FROM search.documents WHERE tenant_id=%s", (tenant.id,))
        count = 0
        with db.cursor().copy("""
            COPY search.documents (tenant_id, product_id, name, sku, manufacturer,
                                   category, dosage_form, pack_size, ingredients) FROM STDIN
        """) as stream:
            for count, line in enumerate(records, 1):
                product = ProductRecord.model_validate_json(line)
                if product.tenant_id != tenant.id or count > expected:
                    raise ValueError("Snapshot mismatch")
                if product.published:
                    stream.write_row(product.row())
            if count != expected:
                raise ValueError("Incomplete snapshot")
        db.execute("ANALYZE search.documents")


def apply_page(db, tenant: Tenant, after: int, page: ChangePage) -> None:
    page.validate_for(tenant.id, after)
    with db.transaction():
        db.execute("""
            INSERT INTO search.index_state (tenant_id, revision) VALUES (%s, 0)
            ON CONFLICT DO NOTHING
        """, (tenant.id,))
        state = db.execute(
            "SELECT revision FROM search.index_state WHERE tenant_id=%s FOR UPDATE",
            (tenant.id,),
        ).fetchone()
        if state["revision"] != after:
            raise ValueError("Stale checkpoint")
        if not page.changes:
            return
        removed = [c.product_id for c in page.changes if c.product is None]
        if removed:
            db.execute(
                "DELETE FROM search.documents WHERE tenant_id=%s AND product_id=ANY(%s)",
                (tenant.id, removed),
            )
        with db.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO search.documents (tenant_id, product_id, name, sku, manufacturer,
                                              category, dosage_form, pack_size, ingredients)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (tenant_id, product_id) DO UPDATE SET
                    name=excluded.name, sku=excluded.sku, manufacturer=excluded.manufacturer,
                    category=excluded.category, dosage_form=excluded.dosage_form,
                    pack_size=excluded.pack_size, ingredients=excluded.ingredients
            """, [c.product.row() for c in page.changes if c.product])
        db.execute("""
            UPDATE search.index_state SET revision=%s, indexed_at=now() WHERE tenant_id=%s
        """, (page.next_revision, tenant.id))
