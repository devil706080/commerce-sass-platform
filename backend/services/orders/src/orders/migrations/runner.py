import os
from pathlib import Path

import psycopg
from psycopg import sql


def migrate():
    schema = sql.Identifier(os.environ["ORDERS_SCHEMA"])
    role = sql.Identifier(os.environ["ORDERS_RUNTIME_ROLE"])
    source = Path(__file__).parents[3] / "migrations" / "001_order_core.sql"
    with psycopg.connect(os.environ["ORDERS_MIGRATOR_DATABASE_URL"]) as connection:
        connection.execute(sql.SQL(source.read_text(encoding="utf-8")).format(
            schema=schema, runtime_role=role,
        ))


if __name__ == "__main__":
    migrate()
