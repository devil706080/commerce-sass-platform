from datetime import datetime
from uuid import UUID

from orders.domain import OrderStatus, purchase_snapshot
from orders.repositories.postgres import OrderRepository, connect


class OrderService:
    def __init__(self, settings: dict, schema: str, tenant: str):
        self.settings = settings
        self.schema = schema
        self.tenant = tenant

    def create(self, quote_id: UUID, purchase: dict, request_key: UUID, expires_at: datetime | None = None) -> dict:
        snapshot = purchase_snapshot(purchase)
        with connect(self.settings) as connection:
            return OrderRepository(connection, self.schema).create(
                quote_id, snapshot, request_key, self.tenant, expires_at,
            )

    def get(self, order_id: UUID) -> dict | None:
        with connect(self.settings) as connection:
            return OrderRepository(connection, self.schema).get(order_id)

    def confirm_cod(self, order_id: UUID) -> dict | None:
        with connect(self.settings) as connection:
            return OrderRepository(connection, self.schema).confirm_cod(order_id, self.tenant)

    def list_orders(self, cursor: UUID | None, limit: int) -> dict:
        with connect(self.settings) as connection:
            rows = OrderRepository(connection, self.schema).list_orders(cursor, limit + 1)
        return {"items": rows[:limit], "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None}

    def fulfil(self, order_id: UUID, target: OrderStatus | None = None) -> dict | None:
        with connect(self.settings) as connection:
            return OrderRepository(connection, self.schema).fulfil(order_id, target)
