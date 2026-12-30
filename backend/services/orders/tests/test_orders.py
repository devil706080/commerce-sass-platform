import json
import os
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory
from time import time
from unittest.mock import patch
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import jwt
import psycopg
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

from orders.api.schemas import Order, Purchase
from orders.domain import purchase_snapshot
from orders.domain import OrderStatus
from orders.main import app
from orders.repositories.postgres import OrderRepository, PurchaseConflict


class OrdersTests(unittest.TestCase):
    def test_checkout_token_required(self):
        with patch.dict(os.environ, {"ORDERS_CHECKOUT_TOKEN": "test", "TENANT_CONTEXT_SIGNING_SECRET": "test"}):
            self.assertEqual(TestClient(app).get(f"/api/v1/orders/{uuid4()}").status_code, 403)
            self.assertEqual(TestClient(app).post(f"/api/v1/orders/{uuid4()}/confirm-cod").status_code, 403)

    @unittest.skipUnless(os.getenv("ORDERS_TEST_DSN"), "Requires a disposable PostgreSQL database")
    def test_concurrent_retry_snapshot_outbox_and_isolation(self):
        dsn = os.environ["ORDERS_TEST_DSN"]
        schema, other = [f"orders_{uuid4().hex}" for _ in range(2)]
        migration = Path("/app/migrations/001_order_core.sql")
        if not migration.exists():
            migration = Path(__file__).resolve().parents[1] / "migrations/001_order_core.sql"
        with psycopg.connect(dsn) as connection:
            for name in (schema, other):
                identifier = sql.Identifier(name)
                connection.execute(sql.SQL("CREATE SCHEMA {}").format(identifier))
                for source in sorted(migration.parent.glob("[0-9][0-9][0-9]_*.sql")):
                    connection.execute(sql.SQL(source.read_text()).format(
                        schema=identifier, runtime_role=sql.Identifier(connection.info.user),
                    ))
        purchase = Purchase.model_validate(dict(
            quote_id=str(uuid4()), customer_subject="customer", currency="INR", delivery_minor=50,
            lines=[dict(product_id=str(uuid4()), name="Original name", sku="SKU",
                        quantity=2, unit_price_minor=1000, tax_minor=100)],
        ))
        request_key = uuid4()

        def create(arguments):
            snapshot, key = arguments
            with psycopg.connect(dsn, row_factory=dict_row) as connection:
                return Order.model_validate(OrderRepository(connection, schema).create(
                    snapshot.quote_id, purchase_snapshot(snapshot.model_dump(mode="json")), key, "test-tenant",
                ))

        with ThreadPoolExecutor(max_workers=6) as executor:
            orders = list(executor.map(create, [(purchase, request_key)] * 6))
        first = orders[0]
        self.assertEqual({order.id for order in orders}, {first.id})
        self.assertEqual(first.snapshot["total_minor"], 2150)
        self.assertEqual(create((purchase, uuid4())).id, first.id)
        deadline = datetime.now(timezone.utc) - timedelta(seconds=1)
        with psycopg.connect(dsn, row_factory=dict_row) as connection:
            repo = OrderRepository(connection, schema)
            snapshot = purchase_snapshot(purchase.model_dump(mode="json"))
            self.assertEqual(repo.create(purchase.quote_id, snapshot, request_key, "test-tenant", deadline)["id"], first.id)
            with self.assertRaises(PurchaseConflict):
                repo.create(uuid4(), snapshot, uuid4(), "test-tenant", deadline)

        with self.assertRaises(PurchaseConflict):
            create((purchase.model_copy(update={"delivery_minor": 75}), uuid4()))
        with self.assertRaises(PurchaseConflict):
            create((purchase.model_copy(update={"quote_id": uuid4()}), request_key))
        with psycopg.connect(dsn, row_factory=dict_row) as connection:
            repo = OrderRepository(connection, schema)
            self.assertEqual(repo.get(first.id)["snapshot"]["lines"][0]["name"], "Original name")
            self.assertEqual(repo.execute("SELECT count(*) FROM {schema}.orders", ()).fetchone()["count"], 1)
            self.assertEqual(repo.execute("SELECT count(*) FROM {schema}.outbox", ()).fetchone()["count"], 1)
            self.assertIsNone(OrderRepository(connection, other).get(first.id))

        with psycopg.connect(dsn, row_factory=dict_row) as connection:
            repo = OrderRepository(connection, schema)
            cod = purchase.model_copy(update={"quote_id": uuid4(), "payment_method": "COD"})
            pending = repo.create(cod.quote_id, purchase_snapshot(cod.model_dump(mode="json")), uuid4(), "test-tenant")
            self.assertEqual(pending["status"], "PENDING_PAYMENT")
            for _ in range(2):
                confirmed = repo.confirm_cod(pending["id"], "test-tenant")
                self.assertEqual(confirmed["status"], "CONFIRMED")
                self.assertIsNone(confirmed["cash_collected_at"])
            self.assertEqual(repo.execute(
                "SELECT count(*) AS count FROM {schema}.outbox WHERE order_id=%s AND event_type=%s",
                (pending["id"], "order.confirmed.v1"),
            ).fetchone()["count"], 1)
            self.assertIsNone(OrderRepository(connection, other).confirm_cod(pending["id"], "other-tenant"))
            with self.assertRaises(PurchaseConflict):
                repo.fulfil(pending["id"], OrderStatus.DELIVERED)
            with self.assertRaises(PurchaseConflict):
                repo.fulfil(pending["id"], None)
            for status in (OrderStatus.PACKED, OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED):
                self.assertEqual(repo.fulfil(pending["id"], status)["status"], status)
            self.assertIsNone(repo.list_orders(None, 20)[0]["cash_collected_at"])
            collected = repo.fulfil(pending["id"], None)["cash_collected_at"]
            self.assertIsNotNone(collected)
            self.assertEqual(repo.fulfil(pending["id"], None)["cash_collected_at"], collected)

    @unittest.skipUnless(os.getenv("ORDERS_TEST_DSN"), "Requires a disposable PostgreSQL database")
    def test_api_tenant_scope_and_read_only_snapshot(self):
        dsn = os.environ["ORDERS_TEST_DSN"]
        migration = Path("/app/migrations/001_order_core.sql")
        if not migration.exists():
            migration = Path(__file__).resolve().parents[1] / "migrations/001_order_core.sql"
        signing_key, checkout_key, password = [uuid4().hex for _ in range(3)]
        with TemporaryDirectory() as directory, psycopg.connect(dsn) as connection:
            headers = []
            for _ in range(2):
                name = f"orders_{uuid4().hex}"
                identifier = sql.Identifier(name)
                connection.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    identifier, sql.Literal(password),
                ))
                connection.execute(sql.SQL("CREATE SCHEMA {}").format(identifier))
                connection.execute(sql.SQL("GRANT USAGE ON SCHEMA {0} TO {0}").format(identifier))
                connection.execute(sql.SQL(migration.read_text()).format(
                    schema=identifier, runtime_role=identifier,
                ))
                Path(directory, name).write_text(json.dumps({"runtime_password": password}))
                token = jwt.encode(dict(
                    iss="platform-control-plane", aud="orders-api", channel="checkout",
                    iat=int(time()), exp=int(time()) + 60, tenant_id=str(uuid4()),
                    database_name=connection.info.dbname, schema_name=name, runtime_role=name,
                    secret_reference=f"local-volume://{name}",
                ), signing_key, algorithm="HS256")
                headers.append({"X-Tenant-Context": token, "X-Orders-Checkout-Token": checkout_key})
            connection.commit()
            with patch.dict(os.environ, {
                "ORDERS_CHECKOUT_TOKEN": checkout_key, "TENANT_CONTEXT_SIGNING_SECRET": signing_key,
                "ORDERS_DB_HOST": connection.info.host, "ORDERS_DB_PORT": str(connection.info.port),
                "PROVISIONED_SECRETS_DIR": directory,
            }):
                client = TestClient(app)
                body = dict(quote_id=str(uuid4()), customer_subject="customer", currency="INR",
                            delivery_minor=0, lines=[dict(product_id=str(uuid4()), name="Snapshot",
                            sku="SKU", quantity=1, unit_price_minor=100, tax_minor=0)])
                result = client.post("/api/v1/orders", json=body,
                                     headers={**headers[0], "Idempotency-Key": str(uuid4())})
                self.assertEqual(result.status_code, 201, result.text)
                path = "/api/v1/orders/" + result.json()["id"]
                self.assertEqual(client.get(path, headers=headers[1]).status_code, 404)
                self.assertEqual(client.get(path, headers=headers[0]).json(), result.json())
                first_role = jwt.decode(headers[0]["X-Tenant-Context"], signing_key,
                                        audience="orders-api", algorithms=["HS256"])["runtime_role"]
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    with psycopg.connect(dsn, user=first_role, password=password) as runtime:
                        runtime.execute(sql.SQL("UPDATE {}.orders SET snapshot=snapshot").format(
                            sql.Identifier(first_role),
                        ))


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(os.getenv("ORDERS_TEST_DSN"), "Disposable PostgreSQL required")
class CancellationTests(unittest.TestCase):
    def test_cancellation_is_owned_retryable_and_blocks_dispatch(self):
        from orders.services.cancellation import cancel_order

        dsn = os.environ["ORDERS_TEST_DSN"]
        schema = "cancel_" + uuid4().hex
        with psycopg.connect(dsn, row_factory=dict_row) as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            for source in sorted(Path("/app/migrations").glob("*.sql")):
                db.execute(sql.SQL(source.read_text()).format(
                    schema=sql.Identifier(schema), runtime_role=sql.Identifier(db.info.user)))
            repo = OrderRepository(db, schema)
            legacy = repo.create(uuid4(), {"customer_subject": "buyer"}, uuid4(), "tenant")["id"]
            with self.assertRaises(PurchaseConflict):
                repo.begin_cancel(legacy, "buyer", "buyer", "Other")
            snapshot = {"customer_subject": "buyer", "payment_method": "COD"}
            key = uuid4()
            order = repo.create(uuid4(), snapshot, key, "tenant")["id"]
            repo.confirm_cod(order, "tenant")
            repo.fulfil(order, OrderStatus.PACKED)
            db.commit()
            args = (({"conninfo": dsn}, schema, "tenant"), "shop.test", order,
                    "No longer needed", "buyer", "buyer")
            with patch.dict(os.environ, {"INVENTORY_CANCELLATION_TOKEN": "test"}), patch(
                    "orders.services.cancellation.restore_stock") as stock:
                with self.assertRaises(LookupError):
                    cancel_order(*args[:-2], "other", "other")
                stock.assert_not_called()
                stock.side_effect = RuntimeError("timeout")
                with self.assertRaises(RuntimeError):
                    cancel_order(*args)
                stock.assert_called_once_with("tenant", "shop.test", key, "checkout")
                with self.assertRaises(PurchaseConflict):
                    repo.fulfil(order, OrderStatus.OUT_FOR_DELIVERY)
                stock.side_effect = None
                for _ in range(2):
                    self.assertEqual(cancel_order(*args)["status"], "CANCELLED")
                self.assertEqual(stock.call_count, 2)
                self.assertEqual(repo.get(order)["status"], "CANCELLED")
                self.assertEqual(repo.execute(
                    "SELECT count(*) n FROM {schema}.outbox WHERE event_type='order.cancelled.v1'",
                    ()).fetchone()["n"], 1)
                after = repo.create(uuid4(), snapshot, uuid4(), "tenant")["id"]
                repo.confirm_cod(after, "tenant")
                repo.fulfil(after, OrderStatus.PACKED)
                repo.fulfil(after, OrderStatus.OUT_FOR_DELIVERY)
                with self.assertRaises(PurchaseConflict):
                    repo.begin_cancel(after, None, "admin", "Other")
