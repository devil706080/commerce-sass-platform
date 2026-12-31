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

    def notification_products(self, event_ids, subject):
        with connect(self.settings) as connection:
            return OrderRepository(connection, self.schema).notification_products(event_ids, subject)

    def list_orders(self, cursor: UUID | None, limit: int, start=None, end=None, status=None, order_id=None) -> dict:
        with connect(self.settings) as connection:
            repo = OrderRepository(connection, self.schema)
            maximum = repo.delivery_limit()
            rows = repo.list_orders(cursor, limit + 1, start, end, status, order_id)
        return {"items": rows[:limit], "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None,
                "max_attempts": maximum}

    def fulfil(self, order_id: UUID, target: OrderStatus | None = None, attempt: int = 1) -> dict | None:
        with connect(self.settings) as connection:
            return OrderRepository(connection, self.schema).fulfil(order_id, target, attempt)

    def customer_orders(self, subject: str, order_id: UUID | None, cursor: UUID | None, limit: int, q: str, days: int, unshipped: bool):
        with connect(self.settings) as connection:
            rows = OrderRepository(connection, self.schema).customer_orders(subject, order_id, cursor, limit + 1, q, days, unshipped)
        return {"items": rows[:limit], "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None}

    def submit_request(self, order_id, subject, request):
        with connect(self.settings) as connection:
            return OrderRepository(connection, self.schema).submit_request(order_id, subject, request)

    def review_summaries(self, product_ids):
        with connect(self.settings) as connection:
            return OrderRepository(connection, self.schema).review_summaries(product_ids)

    def reviews(self, product_id, rating, since, sort, offset):
        with connect(self.settings) as connection:
            return OrderRepository(connection,self.schema).reviews(product_id,rating,since,sort,offset)

    def return_policy(self, product_id, days=None):
        with connect(self.settings) as connection:
            repo = OrderRepository(connection,self.schema)
            if days is not None:
                repo.execute("INSERT INTO {schema}.product_return_policy(product_id,return_days) VALUES(%s,%s) "
                             "ON CONFLICT(product_id) DO UPDATE SET return_days=excluded.return_days",(product_id,days))
            return repo.execute("SELECT COALESCE((SELECT return_days FROM {schema}.product_return_policy "
                                "WHERE product_id=%s),10) AS return_days",(product_id,)).fetchone()
