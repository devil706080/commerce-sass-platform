from datetime import datetime
from uuid import UUID

from orders.domain import purchase_snapshot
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
