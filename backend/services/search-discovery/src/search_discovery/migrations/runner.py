from pathlib import Path

from psycopg import sql

from search_discovery.core.security import Tenant
from search_discovery.repositories.database import connect


def migrate(tenant: Tenant) -> None:
    directory = Path(__file__).resolve().parents[3] / "migrations"
    files = sorted(directory.glob("*.sql"))
    if not files:
        raise FileNotFoundError("Search migrations missing")
    with connect(tenant, migration=True) as db:
        for file in files:
            statement = sql.SQL(file.read_text(encoding="utf-8")).format(
                schema=sql.Identifier("search"), runtime=sql.Identifier(tenant.role("rt"))
            )
            db.execute(statement)
