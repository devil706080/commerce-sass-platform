import json
import os
from pathlib import Path
from urllib.parse import quote_plus

import psycopg
from psycopg import sql


def safe_identifier(value: str) -> str:
    if not value or not value.replace("_", "").isalnum(): raise ValueError("Invalid migration identifier")
    return sql.Identifier(value).as_string()


def migrate() -> None:
    database_url = os.getenv("CART_MIGRATOR_DATABASE_URL")
    if not database_url:
        secret = json.loads(Path(os.environ["CART_SECRET_FILE"]).read_text(encoding="utf-8"))
        database_url = "postgresql://{}:{}@{}:{}/{}".format(quote_plus(os.environ["CART_MIGRATOR_ROLE"]), quote_plus(secret["migrator_password"]), os.getenv("CART_DB_HOST", "postgres"), int(os.getenv("CART_DB_PORT", "5432")), os.environ["CART_DATABASE_NAME"])
    schema = safe_identifier(os.getenv("CART_SCHEMA", "cart")); runtime_role = safe_identifier(os.environ["CART_RUNTIME_ROLE"])
    with psycopg.connect(database_url, autocommit=True) as connection:
        for path in sorted((Path(__file__).parents[2] / "migrations").glob("[0-9][0-9][0-9]_*.sql")):
            connection.execute(path.read_text(encoding="utf-8").replace("{schema}", schema).replace("{runtime_role}", runtime_role))


if __name__ == "__main__": migrate()
