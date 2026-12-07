import json
from datetime import datetime
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from orders.config.settings import database_address, secrets_directory
from orders.domain import OrderStatus, next_fulfilment_status


class PurchaseConflict(Exception):
    pass


class OrderRepository:
    def __init__(self, connection, schema: str):
        self.connection = connection
        self.schema = sql.Identifier(schema)

    def execute(self, query: str, parameters: tuple):
        return self.connection.execute(sql.SQL(query).format(schema=self.schema), parameters)

    def get(self, order_id: UUID) -> dict | None:
        row = self.execute(
            "SELECT id,status,snapshot FROM {schema}.orders WHERE id=%s", (order_id,),
        ).fetchone()
        return row

    def confirm_cod(self, order_id: UUID, tenant_id: str) -> dict | None:
        with self.connection.transaction():
            row = self.execute(
                "SELECT id,status,snapshot,cash_collected_at FROM {schema}.orders WHERE id=%s FOR UPDATE",
                (order_id,),
            ).fetchone()
            if row is None:
                return None
            if row["snapshot"].get("payment_method") != "COD":
                raise PurchaseConflict("Order does not use cash on delivery")
            if row["status"] == OrderStatus.PENDING_PAYMENT:
                row = self.execute(
                    "UPDATE {schema}.orders SET status='CONFIRMED' WHERE id=%s "
                    "RETURNING id,status,snapshot,cash_collected_at", (order_id,),
                ).fetchone()
                self.execute(
                    "INSERT INTO {schema}.outbox (order_id,event_type,payload) VALUES (%s,%s,%s)",
                    (order_id, "order.confirmed.v1",
                     Jsonb({"order_id": str(order_id), "tenant_id": tenant_id})),
                )
            return row

    def list_orders(self, cursor: UUID | None, limit: int) -> list[dict]:
        return self.execute(
            "SELECT id,status,snapshot,cash_collected_at FROM {schema}.orders "
            "WHERE %s::uuid IS NULL OR (created_at,id) < "
            "(SELECT created_at,id FROM {schema}.orders WHERE id=%s) "
            "ORDER BY created_at DESC,id DESC LIMIT %s",
            (cursor, cursor, limit),
        ).fetchall()

    def fulfil(self, order_id: UUID, target: OrderStatus | None) -> dict | None:
        with self.connection.transaction():
            row = self.execute(
                "SELECT id,status,snapshot,cash_collected_at FROM {schema}.orders WHERE id=%s FOR UPDATE",
                (order_id,),
            ).fetchone()
            if row is None:
                return None
            if row["snapshot"].get("payment_method") != "COD":
                raise PurchaseConflict("Order does not use cash on delivery")
            if target is None:
                if row["status"] != OrderStatus.DELIVERED:
                    raise PurchaseConflict("Cash collection requires a delivered order")
                return self.execute(
                    "UPDATE {schema}.orders SET cash_collected_at=COALESCE(cash_collected_at,now()) "
                    "WHERE id=%s RETURNING id,status,snapshot,cash_collected_at", (order_id,),
                ).fetchone()
            if row["status"] == target:
                return row
            if next_fulfilment_status(row["status"]) != target:
                raise PurchaseConflict("Invalid fulfilment transition")
            return self.execute(
                "UPDATE {schema}.orders SET status=%s WHERE id=%s "
                "RETURNING id,status,snapshot,cash_collected_at", (target.value, order_id),
            ).fetchone()

    def create(self, quote_id: UUID, snapshot: dict, request_key: UUID, tenant_id: str,
               expires_at: datetime | None = None) -> dict:
        with self.connection.transaction():
            self.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                         (f"{self.schema.as_string(self.connection)}:order:{quote_id}",))
            created = self.execute(
                "INSERT INTO {schema}.orders (quote_id,snapshot) SELECT %s,%s WHERE %s::timestamptz IS NULL OR %s::timestamptz > clock_timestamp() "
                "ON CONFLICT (quote_id) DO NOTHING RETURNING id,status,snapshot",
                (quote_id, Jsonb(snapshot), expires_at, expires_at),
            ).fetchone()
            row = created or self.execute(
                "SELECT id,status,snapshot FROM {schema}.orders WHERE quote_id=%s",
                (quote_id,),
            ).fetchone()
            if row is None:
                raise PurchaseConflict("Stock reservation expired")
            if row["snapshot"] != snapshot:
                raise PurchaseConflict("Quote already used with a different snapshot")

            claimed = self.execute(
                "INSERT INTO {schema}.order_requests (request_key,order_id) VALUES (%s,%s) "
                "ON CONFLICT (request_key) DO NOTHING RETURNING order_id",
                (request_key, row["id"]),
            ).fetchone()
            if claimed is None:
                existing = self.execute(
                    "SELECT order_id FROM {schema}.order_requests WHERE request_key=%s",
                    (request_key,),
                ).fetchone()
                if existing["order_id"] != row["id"]:
                    raise PurchaseConflict("Idempotency key already used for another quote")

            if created:
                self.execute(
                    "INSERT INTO {schema}.outbox (order_id,event_type,payload) VALUES (%s,%s,%s)",
                    (row["id"], "order.pending.v1",
                     Jsonb({"order_id": str(row["id"]), "tenant_id": tenant_id})),
                )
            return row


def connect(settings: dict):
    return psycopg.connect(**settings, row_factory=dict_row, connect_timeout=3,
                           options="-c statement_timeout=5000 -c lock_timeout=3000")


def tenant_database(claims: dict) -> dict:
    prefix = "local-volume://"
    reference = claims["secret_reference"]
    filename = reference.removeprefix(prefix)
    if (not reference.startswith(prefix) or not filename
            or Path(filename).name != filename or filename in {".", ".."}):
        raise ValueError("Invalid secret reference")
    secret = json.loads((secrets_directory() / filename).read_text(encoding="utf-8"))
    return {
        **database_address(),
        "dbname": claims["database_name"],
        "user": claims["runtime_role"],
        "password": secret["runtime_password"],
    }
