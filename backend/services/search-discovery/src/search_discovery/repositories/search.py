from search_discovery.api.schemas.search import SearchQuery
from search_discovery.core.security import Tenant
from search_discovery.repositories.database import readers


class StaleCursor(Exception):
    pass


class IndexUnavailable(Exception):
    pass


def search(tenant: Tenant, query: SearchQuery, terms: str, after: tuple | None):
    params = {"tenant": tenant.id, "terms": terms, "q": query.q, "limit": query.limit + 1}
    filters = []
    if query.category:
        filters.append("category = %(category)s")
        params["category"] = query.category
    for column in ("manufacturer", "dosage_form"):
        value = getattr(query, column)
        if value:
            filters.append(f"lower({column}) = lower(%({column})s)")
            params[column] = value
    where = "".join(" AND " + clause for clause in filters)
    with readers.acquire(tenant) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        state = db.execute(
            "SELECT revision FROM search.index_state WHERE tenant_id=%(tenant)s", params
        ).fetchone()
        if not state:
            raise IndexUnavailable
        seek = ""
        if after:
            revision, score, product = after
            if revision != state["revision"]:
                raise StaleCursor("Search results changed. Restart your search.")
            params.update(score=score, product=product)
            seek = "WHERE (score, product_id) < (%(score)s, %(product)s)"
        rows = db.execute(f"""
            WITH ranked AS (
                SELECT product_id, name, manufacturer, dosage_form, pack_size,
                    CASE WHEN lower(sku)=lower(%(q)s) THEN 3000
                         WHEN lower(name)=lower(%(q)s) THEN 2000
                         ELSE 0 END
                    + floor(ts_rank(terms, keywords, 32)*1000)::int AS score
                FROM search.documents, to_tsquery('simple', %(terms)s) AS keywords
                WHERE tenant_id=%(tenant)s
                  AND (terms @@ keywords OR lower(sku)=lower(%(q)s)) {where}
            )
            SELECT * FROM ranked {seek}
            ORDER BY score DESC, product_id DESC LIMIT %(limit)s
        """, params).fetchall()
        return state["revision"], rows
