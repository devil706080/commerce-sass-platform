from search_discovery.core.security import Tenant
from search_discovery.repositories.database import connect
from search_discovery.repositories.feed import Feed
from search_discovery.repositories.index import apply_page


def sync(tenant: Tenant, host: str, feed: Feed, pages: int) -> bool:
    """Return True when more work remains. Close the session to release its lock."""
    with connect(tenant, migration=True) as db:
        db.autocommit = True
        db.execute("SET statement_timeout = '10s'")
        lock = db.execute(
            "SELECT pg_try_advisory_lock(%s) AS acquired", (tenant.id.int % (2**63),)
        ).fetchone()
        if not lock["acquired"]:
            return True
        state = db.execute(
            "SELECT revision FROM search.index_state WHERE tenant_id=%s", (tenant.id,)
        ).fetchone()
        after = state["revision"] if state else 0
        for _ in range(pages):
            page = feed.page(host, after)
            if page.changes or state is None:
                apply_page(db, tenant, after, page)
            else:
                page.validate_for(tenant.id, after)
            after = page.next_revision
            if not page.has_more:
                return False
        return True


def verify(tenant: Tenant, host: str, feed: Feed) -> int:
    """Compare the complete public projection with the read-only index before activation."""
    after = count = 0
    with connect(tenant) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        while True:
            page = feed.page(host, after)
            page.validate_for(tenant.id, after)
            expected = {c.product_id: c.product.row() for c in page.changes if c.product}
            rows = db.execute("""
                SELECT tenant_id, product_id, name, sku, manufacturer, category, dosage_form,
                       pack_size, ingredients FROM search.documents
                WHERE tenant_id=%s AND product_id=ANY(%s)
            """, (tenant.id, list(expected))).fetchall()
            if {row["product_id"]: tuple(row.values()) for row in rows} != expected:
                raise ValueError("Index content mismatch")
            count += len(rows)
            after = page.next_revision
            if not page.has_more:
                break
        state = db.execute("""
            SELECT revision, (SELECT count(*) FROM search.documents) AS total
            FROM search.index_state WHERE tenant_id=%s
        """, (tenant.id,)).fetchone()
        if not state or state["revision"] != after or count != state["total"]:
            raise ValueError("Index checkpoint or count mismatch")
    return count
