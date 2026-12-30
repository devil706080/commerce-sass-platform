import os
from pathlib import Path
from uuid import uuid4
from unittest.mock import Mock

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

from orders.api.schemas import DeliveryAction
from orders.domain import OrderStatus
from orders.repositories.postgres import OrderRepository, PurchaseConflict
from orders.services.delivery import process_delivery


@pytest.mark.parametrize("retry_success", [True, False])
def test_delivery_lifecycle(monkeypatch, retry_success):
    dsn = os.environ["ORDERS_TEST_DSN"]
    name = "returns_" + uuid4().hex
    staff = uuid4()
    access = ({"conninfo": dsn}, name, "tenant")
    with psycopg.connect(dsn, row_factory=dict_row) as db:
        schema = sql.Identifier(name)
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        for source in sorted((Path(__file__).resolve().parents[1] / "migrations").glob("*.sql")):
            db.execute(sql.SQL(source.read_text()).format(
                schema=schema, runtime_role=sql.Identifier(db.info.user)))
        repo = OrderRepository(db, name)
        snapshot = {"customer_subject": "buyer", "payment_method": "COD", "currency": "INR",
                    "lines": [{"sku": sku, "product_id": str(uuid4()), "quantity": 1} for sku in ("A", "B")]}
        order = repo.create(uuid4(), snapshot, uuid4(), "tenant")["id"]
        repo.confirm_cod(order, "tenant")
        repo.fulfil(order, OrderStatus.PACKED)
        repo.fulfil(order, OrderStatus.OUT_FOR_DELIVERY)
        assert repo.delivery_limit() == 3
        repo.delivery_limit(2)
        db.commit()

        def act(action, attempt=2, **kw):
            command = DeliveryAction(action=action, attempt=attempt, **kw)
            return process_delivery(access, order, command, staff, "admin.test", "Bearer test")

        for _ in range(2):
            act("FAIL", 1, reason="Customer unavailable")
        act("RETRY", 1)
        with pytest.raises(PurchaseConflict):
            act("FAIL", 1, reason="Other")
        with pytest.raises(PurchaseConflict):
            repo.fulfil(order, OrderStatus.DELIVERED, 1)
        if retry_success:
            repo.fulfil(order, OrderStatus.DELIVERED, 2)
            assert repo.fulfil(order, None)["cash_collected_at"]
            return
        act("FAIL", reason="Customer refused")
        with pytest.raises(PurchaseConflict):
            act("RETRY")
        act("RETURN")
        with pytest.raises(PurchaseConflict):
            repo.fulfil(order, None)
        act("RECEIVE")
        act("INSPECT", sku="A", disposition="HOLD")
        with pytest.raises(PurchaseConflict):
            act("COMPLETE")
        stock = Mock(side_effect=ValueError("timeout"))
        monkeypatch.setattr("orders.services.delivery.apply_inventory", stock)
        monkeypatch.setattr("orders.services.delivery.verify_general", Mock())
        act("INSPECT", sku="B", disposition="RESTOCK")
        with pytest.raises(ValueError):
            act("COMPLETE")
        stock.side_effect = None
        for _ in range(2):
            assert act("COMPLETE") == "RTO_COMPLETED"
        assert stock.call_count == 2
        assert stock.call_args.args[3]["sku"] == "B"
        assert len(repo.list_orders(None, 1)[0]["delivery_history"]) == 8
        assert len(repo.customer_orders("buyer", order, None, 1, "", 0, False)[0]["delivery_history"]) == 6
        with pytest.raises(PurchaseConflict):
            repo.fulfil(order, None)
