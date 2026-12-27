import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from cart.config.settings import Settings
from cart.domain import CartConflict
from cart.repositories.postgres import CartRepository
from cart.api.schemas import ValidatedProduct
from cart.services.cart import CartService


def test_cart_serializes_adds_and_rolls_back_failed_idempotency_claims():
    database_url = os.getenv("CART_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Disposable Cart PostgreSQL database is not configured")
    schema = f"cart_test_{uuid4().hex}"
    migrations = sorted((Path(__file__).parents[1] / "migrations").glob("*.sql"))
    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute(f"CREATE SCHEMA {schema}")
        role = connection.execute("SELECT current_user").fetchone()[0]
        try:
            for migration in migrations:
                connection.execute(migration.read_text().replace("{schema}", schema)
                               .replace("{runtime_role}", psycopg.sql.Identifier(role).as_string()))
            repo = CartRepository(Settings(database_url=database_url, schema_name=schema))
            product_id = uuid4()

            class Commerce:
                available = 0

                def validate(self, product_id, variant_id, currency):
                    return ValidatedProduct(
                        product_id=product_id, variant_id=variant_id, sku="EXAMPLE",
                        name="Example", estimated_unit_price_cents=100, available_quantity=self.available,
                    )

            commerce = Commerce()
            cart = CartService(repo, commerce)
            active, secret = cart.create(None)
            with pytest.raises(CartConflict):
                cart.add(active.id, product_id, None, 1, None, secret, "same-key", "a" * 64)
            commerce.available = 3
            first = cart.add(active.id, product_id, None, 1, None, secret, "same-key", "a" * 64)
            assert first.lines[0].quantity == 1

            def add(index):
                cart.add(active.id, product_id, None, 1, None, secret, f"parallel-{index}", "b" * 64)

            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(add, range(2)))
            assert cart.get(active.id, None, secret).lines[0].quantity == 3
            commerce.available = 0
            replay = cart.add(active.id, product_id, None, 1, None, secret, "same-key", "a" * 64)
            assert replay.lines[0].quantity == 3
            with pytest.raises(CartConflict):
                cart.add(active.id, product_id, None, 1, None, secret, "save-active", "e" * 64, saved=True)
            assert cart.get(active.id, None, secret).lines[0].quantity == 3
            line_id = replay.lines[0].id
            saved = cart.set_saved(active.id, line_id, True, None, secret, "save-key", "c" * 64)
            assert saved.lines == [] and saved.estimated_subtotal_cents == 0
            assert saved.saved_lines[0].quantity == 3
            with pytest.raises(CartConflict):
                cart.set_saved(active.id, line_id, False, None, secret, "restore-key", "d" * 64)
            assert cart.get(active.id, None, secret).saved_lines[0].id == line_id
            commerce.available = 3
            restored = cart.set_saved(active.id, line_id, False, None, secret, "restore-key", "d" * 64)
            assert restored.saved_lines == [] and restored.estimated_subtotal_cents == 300
            other, token = cart.create(None)
            for key in ["save-first", "save-first", "save-again"]:
                result = cart.add(other.id, product_id, None, 1, None, token, key, "f" * 64, saved=True)
                assert result.lines == [] and result.estimated_subtotal_cents == 0
                assert len(result.saved_lines) == 1 and result.saved_lines[0].quantity == 1
            moved = cart.add(other.id, product_id, None, 1, None, token, "move-item", "g" * 64)
            assert not moved.saved_lines and moved.lines[0].quantity == 1
        finally:
            connection.execute(f"DROP SCHEMA {schema} CASCADE")
