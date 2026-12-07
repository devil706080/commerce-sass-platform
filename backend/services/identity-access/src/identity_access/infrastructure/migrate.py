from pathlib import Path

import psycopg
from psycopg import sql

from identity_access.config.settings import Settings, load_settings


def migrate(settings: Settings) -> None:
    migrations = Path(__file__).parents[3] / "migrations"
    with psycopg.connect(settings.database_url("migrator_password")) as connection:
        for path in sorted(migrations.glob("[0-9][0-9][0-9]_*.sql")):
            connection.execute(sql.SQL(path.read_text(encoding="utf-8")).format(
                schema=sql.Identifier(settings.schema_name),
                runtime_role=sql.Identifier(settings.runtime_role),
            ))



if __name__ == "__main__":
    migrate(load_settings())
