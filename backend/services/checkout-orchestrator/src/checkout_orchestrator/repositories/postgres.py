import json
from pathlib import Path
import psycopg
from uuid import UUID

from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from checkout_orchestrator.domain import Checkout, CheckoutConflict, Stage


class CheckoutRepository:
    def __init__(self, connection, schema: str):
        self.connection = connection
        self.schema = sql.Identifier(schema)

    def execute(self, query: str, parameters: tuple):
        with self.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(sql.SQL(query).format(schema=self.schema), parameters)
            return cursor.fetchone()

    def begin(self, key: UUID, customer_subject: str, request: dict) -> Checkout:
        with self.connection.transaction():
            self.execute(
                "INSERT INTO {schema}.checkout_sessions (id,customer_subject,request) "
                "VALUES (%s,%s,%s) ON CONFLICT (id) DO NOTHING RETURNING id",
                (key, customer_subject, Jsonb(request)),
            )
            checkout = self.get(key, customer_subject)
            if checkout.request != request:
                raise CheckoutConflict("Checkout key is already bound to a different request")
            return checkout

    def get(self, key: UUID, customer_subject: str) -> Checkout:
        with self.connection.transaction():
            row = self.execute(
                "SELECT id,customer_subject,request,stage,state FROM {schema}.checkout_sessions "
                "WHERE id=%s AND customer_subject=%s", (key, customer_subject),
            )
            if row is None:
                raise CheckoutConflict("Checkout session unavailable")
            return Checkout(**{**row, "stage": Stage(row["stage"])})

    def advance(self, checkout: Checkout, stage: Stage, state: dict) -> Checkout:
        with self.connection.transaction():
            self.execute(
                "UPDATE {schema}.checkout_sessions SET stage=%s,state=%s,updated_at=now() "
                "WHERE id=%s AND customer_subject=%s AND stage=%s RETURNING id",
                (stage.value, Jsonb(state), checkout.id, checkout.customer_subject, checkout.stage.value),
            )
            return self.get(checkout.id, checkout.customer_subject)


def connect(config, tenant):
    prefix = "local-volume://"
    filename = tenant.secret_reference.removeprefix(prefix)
    if (not tenant.secret_reference.startswith(prefix) or not filename
            or Path(filename).name != filename or filename in {".", ".."}):
        raise ValueError("Invalid checkout secret reference")
    secret = json.loads((config.provisioned_secrets_dir / filename).read_text(encoding="utf-8"))
    return psycopg.connect(
        host=config.checkout_db_host, port=config.checkout_db_port, dbname=tenant.database,
        user=tenant.role, password=secret["runtime_password"], connect_timeout=3,
        options="-c lock_timeout=3000 -c statement_timeout=5000",
    )
