import os
from pathlib import Path

import psycopg
from psycopg import sql


def migrate():
    schema = sql.Identifier(os.environ["ORDERS_SCHEMA"])
    role = sql.Identifier(os.environ["ORDERS_RUNTIME_ROLE"])
    with psycopg.connect(os.environ["ORDERS_MIGRATOR_DATABASE_URL"]) as connection:
        for source in sorted((Path(__file__).parents[3] / "migrations").glob("[0-9][0-9][0-9]_*.sql")):
            # Earlier status constraints cannot be replayed after newer states are in use.
            superseded = {"002_cod_lifecycle.sql": "cancelled_at", "005_order_cancellation.sql": "delivery_attempt"}
            if source.name in superseded and connection.execute(
                "SELECT 1 FROM information_schema.columns WHERE table_schema=%s "
                "AND table_name='orders' AND column_name=%s", (os.environ["ORDERS_SCHEMA"], superseded[source.name])
            ).fetchone():
                continue
            connection.execute(sql.SQL(source.read_text(encoding="utf-8")).format(
                schema=schema, runtime_role=role,
            ))


if __name__ == "__main__":
    migrate()
