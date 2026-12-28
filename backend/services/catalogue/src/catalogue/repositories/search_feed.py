from uuid import UUID

from psycopg.rows import dict_row

from catalogue.config.settings import Settings
from catalogue.repositories.database import connect, quote_identifier


def read_changes(settings: Settings, tenant_id: UUID, after: int, limit: int) -> dict:
    schema = quote_identifier(settings.schema_name)
    with connect(settings) as db:
        db.execute("SET TRANSACTION READ ONLY")
        db.execute("SET LOCAL statement_timeout = '3s'")
        with db.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                f"""
                WITH page AS MATERIALIZED (
                    SELECT product_id, revision FROM {schema}.search_changes
                    WHERE revision > %s ORDER BY revision LIMIT %s
                )
                SELECT page.revision, page.product_id, p.id, p.name, p.sku, p.published,
                       p.manufacturer, p.dosage_form, p.pack_size, p.composition,
                       p.strength, p.ingredients, c.slug AS category
                FROM page
                LEFT JOIN {schema}.products p ON p.id = page.product_id AND p.published
                LEFT JOIN {schema}.product_categories pc ON pc.product_id = p.id
                LEFT JOIN {schema}.categories c ON c.id = pc.category_id
                ORDER BY page.revision
                """,
                (after, limit + 1),
            )
            rows = cursor.fetchall()

    changes = []
    for row in rows[:limit]:
        revision = row.pop("revision")
        product_id = row.pop("product_id")
        product = dict(row, tenant_id=tenant_id) if row["id"] and row["category"] else None
        changes.append({"revision": revision, "product_id": product_id, "product": product})
    return {
        "tenant_id": tenant_id,
        "changes": changes,
        "next_revision": changes[-1]["revision"] if changes else after,
        "has_more": len(rows) > limit,
    }
