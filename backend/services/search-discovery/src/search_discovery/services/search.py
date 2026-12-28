import re
from uuid import UUID

from search_discovery.api.schemas.search import Hit, Results, SearchQuery
from search_discovery.core.security import Tenant
from search_discovery.repositories.search import search


class InvalidSearch(ValueError):
    pass


def find_products(tenant: Tenant, query: SearchQuery) -> Results:
    words = re.findall(r"[^\W_]+", query.q)
    if not 1 <= len(words) <= 12 or not any(len(word) >= 2 for word in words):
        raise InvalidSearch("Use up to 12 words with at least one two-character term.")
    # Construct operators ourselves. Only the final word can be a prefix.
    terms = " & ".join(words)
    if len(words[-1]) >= 2 and words[-1].isalpha():
        terms += ":*"
    after = None
    if query.cursor is not None:
        try:
            rev, score, product = query.cursor.split(":")
            after = (int(rev), int(score), UUID(product))
            if not 0 <= after[1] <= 4000:
                raise ValueError
        except ValueError:
            raise InvalidSearch("Invalid search cursor.") from None
    revision, rows = search(tenant, query, terms, after)
    cursor = None
    if len(rows) > query.limit:
        last = rows[query.limit - 1]
        cursor = f"{revision}:{last['score']}:{last['product_id']}"
    return Results(items=[Hit.model_validate(row) for row in rows[:query.limit]], next_cursor=cursor)
