import json
import os
from pathlib import Path
from urllib.parse import quote_plus

import psycopg
from psycopg import sql


def safe_identifier(value: str) -> str:
    if not value or not value.replace("_", "").isalnum():
        raise ValueError("Invalid migration identifier")
    return sql.Identifier(value).as_string()


def migrate() -> None:
    database_url = os.getenv("PRICING_MIGRATOR_DATABASE_URL")
    if not database_url:
        secret = json.loads(Path(os.environ["PRICING_SECRET_FILE"]).read_text(encoding="utf-8"))
        database_url = "postgresql://{}:{}@{}:{}/{}".format(
            quote_plus(os.environ["PRICING_MIGRATOR_ROLE"]),
            quote_plus(secret["migrator_password"]),
            os.getenv("PRICING_DB_HOST", "postgres"),
            int(os.getenv("PRICING_DB_PORT", "5432")),
            os.environ["PRICING_DATABASE_NAME"],
        )
    schema = safe_identifier(os.getenv("PRICING_SCHEMA", "pricing"))
    runtime_role = safe_identifier(os.environ["PRICING_RUNTIME_ROLE"])
    migration_directory = Path(__file__).parents[3] / "migrations"
    with psycopg.connect(database_url, autocommit=True) as connection:
        for path in sorted(migration_directory.glob("[0-9][0-9][0-9]_*.sql")):
            statement = path.read_text(encoding="utf-8")
            connection.execute(
                statement.replace("{schema}", schema).replace("{runtime_role}", runtime_role)
            )


if __name__ == "__main__":
    migrate()
