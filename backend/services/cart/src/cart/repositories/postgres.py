from contextlib import contextmanager
from copy import copy
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from cart.config.settings import Settings
from cart.domain import CartConflict, CartNotFound


def identifier(value: str) -> str:
    if not value or not value.replace("_", "").isalnum():
        raise ValueError("invalid SQL identifier")
    return f'"{value}"'


class CartRepository:
    def __init__(self, settings: Settings):
        if not settings.database_url:
            raise RuntimeError("Cart database is not configured")
        self.url = settings.database_url
        self.schema = identifier(settings.schema_name)
        self._transaction = None

    @contextmanager
    def _connection(self):
        if self._transaction is not None:
            yield self._transaction
        else:
            with psycopg.connect(self.url, row_factory=dict_row) as connection:
                yield connection

    @contextmanager
    def mutation(self, *cart_ids: UUID):
        with self._connection() as connection:
            connection.execute(
                f"SELECT id FROM {self.schema}.carts WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                (list(cart_ids),),
            ).fetchall()
            scoped = copy(self)
            scoped._transaction = connection
            yield scoped

    def create(self, owner_type: str, guest_hash: str | None, subject: str | None) -> dict:
        with self._connection() as connection:
            if subject:
                connection.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"{self.schema}:cart:{subject}",),
                )
                existing = connection.execute(f"SELECT * FROM {self.schema}.carts WHERE customer_subject=%s AND status='ACTIVE'", (subject,)).fetchone()
                if existing: return existing
            return connection.execute(f"INSERT INTO {self.schema}.carts(owner_type,guest_token_hash,customer_subject) VALUES(%s,%s,%s) RETURNING *", (owner_type, guest_hash, subject)).fetchone()

    def cart(self, cart_id: UUID) -> dict:
        with self._connection() as connection:
            row = connection.execute(f"SELECT * FROM {self.schema}.carts WHERE id=%s", (cart_id,)).fetchone()
            if not row: raise CartNotFound("Cart not found")
            row["lines"] = connection.execute(f"SELECT * FROM {self.schema}.cart_lines WHERE cart_id=%s ORDER BY created_at,id", (cart_id,)).fetchall()
            return row

    def claim(self, cart_id: UUID, operation: str, key: str, digest: str) -> bool:
        with self._connection() as connection:
            previous = connection.execute(f"SELECT request_hash FROM {self.schema}.cart_idempotency WHERE cart_id=%s AND operation=%s AND idempotency_key=%s", (cart_id, operation, key)).fetchone()
            if previous:
                if previous["request_hash"] != digest: raise CartConflict("Idempotency key was already used with different input")
                return False
            connection.execute(f"INSERT INTO {self.schema}.cart_idempotency(cart_id,operation,idempotency_key,request_hash) VALUES(%s,%s,%s,%s)", (cart_id, operation, key, digest))
            return True

    def line_for_product(self, cart_id: UUID, product_id: UUID, variant_id: UUID | None) -> dict | None:
        with self._connection() as connection:
            return connection.execute(f"SELECT * FROM {self.schema}.cart_lines WHERE cart_id=%s AND product_id=%s AND variant_id IS NOT DISTINCT FROM %s", (cart_id, product_id, variant_id)).fetchone()

    def upsert_line(self, cart_id: UUID, product: dict, quantity: int) -> None:
        with self._connection() as connection:
            current = connection.execute(f"SELECT id FROM {self.schema}.cart_lines WHERE cart_id=%s AND product_id=%s AND variant_id IS NOT DISTINCT FROM %s FOR UPDATE", (cart_id, product["product_id"], product.get("variant_id"))).fetchone()
            if current:
                connection.execute(f"UPDATE {self.schema}.cart_lines SET saved_for_later=false,quantity=%s,sku=%s,product_name=%s,estimated_unit_price_cents=%s,available_quantity=%s,updated_at=now() WHERE id=%s", (quantity, product["sku"], product["name"], product["estimated_unit_price_cents"], product["available_quantity"], current["id"]))
            else:
                connection.execute(f"INSERT INTO {self.schema}.cart_lines(cart_id,product_id,variant_id,sku,product_name,quantity,estimated_unit_price_cents,available_quantity) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)", (cart_id, product["product_id"], product.get("variant_id"), product["sku"], product["name"], quantity, product["estimated_unit_price_cents"], product["available_quantity"]))
            connection.execute(f"UPDATE {self.schema}.carts SET version=version+1,updated_at=now() WHERE id=%s", (cart_id,))

    def update_quantity(self, cart_id: UUID, line_id: UUID, quantity: int, available: int, price: int) -> None:
        with self._connection() as connection:
            result = connection.execute(f"UPDATE {self.schema}.cart_lines SET quantity=%s,available_quantity=%s,estimated_unit_price_cents=%s,updated_at=now() WHERE id=%s AND cart_id=%s", (quantity, available, price, line_id, cart_id))
            if result.rowcount != 1: raise CartNotFound("Cart line not found")
            connection.execute(f"UPDATE {self.schema}.carts SET version=version+1,updated_at=now() WHERE id=%s", (cart_id,))

    def set_saved(self, cart_id: UUID, line_id: UUID, saved: bool) -> None:
        with self._connection() as connection:
            connection.execute(f"UPDATE {self.schema}.cart_lines SET saved_for_later=%s,updated_at=now() WHERE cart_id=%s AND id=%s", (saved, cart_id, line_id))
            connection.execute(f"UPDATE {self.schema}.carts SET version=version+1,updated_at=now() WHERE id=%s", (cart_id,))

    def delete_line(self, cart_id: UUID, line_id: UUID) -> None:
        with self._connection() as connection:
            result = connection.execute(f"DELETE FROM {self.schema}.cart_lines WHERE id=%s AND cart_id=%s", (line_id, cart_id))
            if result.rowcount != 1: raise CartNotFound("Cart line not found")
            connection.execute(f"UPDATE {self.schema}.carts SET version=version+1,updated_at=now() WHERE id=%s", (cart_id,))

    def clear(self, cart_id: UUID) -> None:
        with self._connection() as connection:
            connection.execute(f"DELETE FROM {self.schema}.cart_lines WHERE cart_id=%s", (cart_id,))
            connection.execute(f"UPDATE {self.schema}.carts SET version=version+1,updated_at=now() WHERE id=%s", (cart_id,))

    def merge(self, guest_cart_id: UUID, customer_cart_id: UUID, products: list[dict]) -> None:
        with self._connection() as connection:
            connection.execute(f"SELECT id FROM {self.schema}.carts WHERE id IN (%s,%s) FOR UPDATE", (guest_cart_id, customer_cart_id)).fetchall()
            for product in products:
                self.upsert_line(customer_cart_id, product, product["quantity"])
                if product.get("saved_for_later"):
                    line = self.line_for_product(customer_cart_id, product["product_id"], product["variant_id"])
                    self.set_saved(customer_cart_id, line["id"], True)
            connection.execute(f"UPDATE {self.schema}.carts SET version=version+1,updated_at=now() WHERE id=%s", (customer_cart_id,))
            connection.execute(f"UPDATE {self.schema}.carts SET status='MERGED',merged_into_cart_id=%s,updated_at=now() WHERE id=%s", (customer_cart_id, guest_cart_id))
