import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

from fastapi import Request
from fastapi.testclient import TestClient

from orders.api.dependencies import authorize_staff
from orders.main import app
from orders.api.schemas import ReturnUpdate
from orders.domain import OrderStatus
from orders.repositories.postgres import OrderRepository, PurchaseConflict
from orders.services.returns import update_return


pytestmark = pytest.mark.skipif(not os.getenv("ORDERS_TEST_DSN"), reason="Needs disposable Postgres")


@pytest.mark.parametrize("kind,resolution", [
    ("return", "COMPLETED"), ("replacement", "COMPLETED"), ("replacement", "REFUND_REQUESTED"),
])
def test_return_lifecycle(kind, resolution, monkeypatch):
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
                    "total_minor": 850, "lines": [{"sku": sku, "product_id": str(uuid4()),
                               "name": sku, "quantity": 2, "unit_price_minor": 200, "tax_minor": 12} for sku in ("A", "B")]}
        order = repo.create(uuid4(), snapshot, uuid4(), "tenant")["id"]
        request = {"kind": kind, "sku": "A", "message": "Wrong item"}
        with pytest.raises(PurchaseConflict):
            repo.submit_request(order, "buyer", request)
        repo.confirm_cod(order, "tenant")
        for status in (OrderStatus.PACKED, OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED):
            repo.fulfil(order, status)
        if kind == "replacement":
            repo.fulfil(order, None)
        assert not repo.submit_request(order, "different", request)
        assert repo.submit_request(order, "buyer", request)
        assert repo.submit_request(order, "buyer", dict(request, sku="B"))
        with pytest.raises(PurchaseConflict):
            repo.submit_request(order, "buyer", dict(request, kind="return"))
        db.commit()

        def change(stage, sku="A", **values):
            update_return(access, order, ReturnUpdate(stage=stage, sku=sku, **values), staff)

        with pytest.raises(LookupError):
            change("APPROVED", "missing")
        with pytest.raises(PurchaseConflict):
            change("RECEIVED")
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(change, ["APPROVED"] * 3))
        change("REJECTED", "B", reason="Item mismatch")
        with pytest.raises(PurchaseConflict):
            change("APPROVED", "B")
        change("PICKED_UP")
        change("RECEIVED")
        change("INSPECTED", disposition="HOLD")
        with pytest.raises(PurchaseConflict):
            change("INSPECTED", disposition="HOLD", reason="unexpected")
        customer = repo.customer_orders("buyer", order, None, 1, "", 0, False)[0]
        assert customer["status"] == "DELIVERED"
        assert customer["requests"] == repo.list_orders(None, 1)[0]["requests"]
        by_sku = {r["sku"]: r for r in customer["requests"]}
        assert by_sku["B"]["reason"] == "Item mismatch"
        assert by_sku["A"]["disposition"] == "HOLD"
        assert "staff_id" not in by_sku["A"]
        assert repo.execute("SELECT count(*) n FROM {schema}.return_history", ()).fetchone()["n"] == 5
        from unittest.mock import Mock
        stock = Mock(side_effect=ValueError("lost response"))
        monkeypatch.setattr("orders.services.returns.apply_inventory", stock)
        if kind == "replacement":
            with pytest.raises(ValueError):
                change("COMPLETED")
            from orders.services.returns import StockShortage
            stock.side_effect = StockShortage()
            change("COMPLETED")
            change("COMPLETED")
            assert repo.lock_return(order, "A")["stage"] == "WAITING_STOCK"
            db.commit()
            stock.side_effect = None
            if resolution == "REFUND_REQUESTED":
                change(resolution)
                change(resolution)
                with pytest.raises(PurchaseConflict):
                    change("COMPLETED")
                assert len(repo.list_orders(None, 10)) == 1
                assert repo.execute("SELECT amount_minor FROM {schema}.cod_refunds", ()).fetchall() == [
                    {"amount_minor": 412}]
                return
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(change, ["COMPLETED"] * 3))
        assert not repo.execute("SELECT * FROM {schema}.cod_refunds", ()).fetchall()
        history = repo.list_orders(None, 5)
        if kind == "replacement":
            assert len(history) == 2
            child = history[0]
            cutoff = child["created_at"]
            assert repo.list_orders(None, 1, start=cutoff)[0]["id"] == child["id"]
            assert repo.list_orders(None, 1, end=cutoff)[0]["id"] == order
            assert repo.list_orders(child["id"], 1, status="DELIVERED")[0]["id"] == order
            assert not repo.list_orders(child["id"], 1, start=cutoff)
            assert child["snapshot"]["replacement_for"] == str(order)
            assert child["snapshot"]["total_minor"] == 0
            assert child["id"] == next(r for r in history[1]["requests"] if r["sku"] == "A")["replacement_id"]
            for stage in (OrderStatus.PACKED, OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED):
                repo.fulfil(child["id"], stage)
            with pytest.raises(PurchaseConflict):
                repo.fulfil(child["id"], None)
        else:
            assert len(history) == 1
            stock.assert_not_called()
            repo.fulfil(order, None)
            repo.fulfil(order, None)
            assert repo.execute("SELECT amount_minor FROM {schema}.cod_refunds", ()).fetchall() == [
                {"amount_minor": 412}]
            db.commit()
            check_refund(access, staff, order, repo)


@pytest.mark.parametrize("kind,rx,allowed", [
    ("medicine", False, False), (None, False, False), ("general", True, False),
    ("general", False, True),
])
def test_catalogue_restock_policy(monkeypatch, kind, rx, allowed):
    from unittest.mock import patch
    from orders.services.returns import verify_general

    product = uuid4()
    for name in ("CONTROL_PLANE_INTERNAL_URL", "CATALOGUE_API_INTERNAL_URL", "TENANT_CONTEXT_BROKER_TOKEN"):
        monkeypatch.setenv(name, "test")
    with patch("orders.services.returns.httpx.Client") as client:
        gateway = client.return_value.__enter__.return_value
        gateway.post.return_value.json.return_value = {"token": "context"}
        gateway.get.return_value.json.return_value = {
            "id": str(product), "sku": "A", "product_type": kind, "prescription_required": rx,
            "manufacturer": "Test", "pack_size": "1 unit",
        }
        if allowed:
            verify_general("admin.test", "Bearer test", product, "A")
        else:
            with pytest.raises(PurchaseConflict):
                verify_general("admin.test", "Bearer test", product, "A")
        with pytest.raises(PurchaseConflict):
            verify_general("admin.test", "Bearer test", product, "B")
        gateway.get.return_value.json.return_value["manufacturer"] = None
        with pytest.raises(PurchaseConflict):
            verify_general("admin.test", "Bearer test", product, "A")


def test_staff_api_tenant_boundary_and_history_grants():
    dsn = os.environ["ORDERS_TEST_DSN"]
    order = uuid4()
    path = f"/api/v1/admin/orders/{order}/returns"
    payload = {"sku": "A", "stage": "APPROVED"}
    roles = []
    with psycopg.connect(dsn) as db:
        for _ in range(2):
            name = "role_" + uuid4().hex
            role = sql.Identifier(name)
            password = uuid4().hex
            db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role, sql.Literal(password)))
            db.execute(sql.SQL("CREATE SCHEMA {}").format(role))
            db.execute(sql.SQL("GRANT USAGE ON SCHEMA {0} TO {0}").format(role))
            for source in sorted((Path(__file__).resolve().parents[1] / "migrations").glob("*.sql")):
                db.execute(sql.SQL(source.read_text()).format(schema=role, runtime_role=role))
            roles.append((dict(conninfo=dsn, user=name, password=password), name, name))
        first = sql.Identifier(roles[0][1])
        db.execute(sql.SQL("INSERT INTO {}.orders(id,quote_id,status,snapshot) "
                           "VALUES (%s,gen_random_uuid(),'DELIVERED',%s)").format(first), (order, "{}"))
        db.execute(sql.SQL("INSERT INTO {}.customer_requests(order_id,sku,kind,message) "
                           "VALUES (%s,'A','return','Broken')").format(first), (order,))
    client = TestClient(app)
    assert client.post(path, json=payload).status_code == 401

    principal = str(uuid4())

    def staff(request: Request):
        request.state.staff_id = principal
        request.state.order_host = "admin.test"
        return roles[index]

    queue = "/api/v1/admin/orders/refunds"
    assert client.get(queue).status_code == 401
    with psycopg.connect(dsn) as db:
        db.execute(sql.SQL("INSERT INTO {}.cod_refunds(order_id,sku,currency,amount_minor) "
                           "VALUES (%s,'A','INR',100),(%s,'B','INR',200),(%s,'C','INR',300)").format(first),
                   (order, order, order))
    app.dependency_overrides[authorize_staff] = staff
    try:
        index = 1
        assert client.post(path, json=payload).status_code == 404
        index = 0
        page = client.get(queue, params={"limit": 1}).json()
        # Legacy snapshots without a matching line must not appear in the queue.
        assert not page["items"]
        with psycopg.connect(dsn) as db:
            from psycopg.types.json import Jsonb
            db.execute(sql.SQL("UPDATE {}.orders SET snapshot=%s").format(first),
                       (Jsonb({"lines": [{"sku": sku, "quantity": 1, "name": sku} for sku in "ABC"]}),))
        page = client.get(queue, params={"limit": 1}).json()
        item = page["items"][0]
        assert page["next_cursor"] == item["id"]
        assert len(client.get(queue, params={"cursor": page["next_cursor"]}).json()["items"]) == 2
        assert not client.get(queue, params={"end": item["created_at"], "start": item["created_at"]}).is_success
        target = queue + "/" + item["id"]
        index = 1
        assert client.get(queue).json()["items"] == []
        assert client.post(target, json=payload | {"sku": None}).status_code == 422
        assert client.post(target, json={"stage": "APPROVED"}).status_code == 404
        index = 0
        assert client.post(target, json={"stage": "REJECTED"}).status_code == 422
        assert client.post(target, json={"stage": "APPROVED", "amount_minor": 2}).status_code == 422
        assert client.post(target, json={"stage": "REJECTED", "reason": "Already settled"}).is_success
        assert client.post(target, json={"stage": "APPROVED"}).status_code == 409
        for n, row in enumerate(client.get(queue, params={"stage": "PENDING"}).json()["items"]):
            url = queue + "/" + row["id"]
            for step in ("APPROVED", "PROCESSING"):
                assert client.post(url, json={"stage": step}).is_success
            assert client.post(url, json={"stage": "COMPLETED"}).status_code == 422
            paid = client.post(url, json={"stage": "COMPLETED", "reference": ["ref-01", "REF-01"][n]})
            assert paid.status_code == (200 if n == 0 else 409)
        assert client.post(path, json=dict(payload, stage="REJECTED")).status_code == 422
        assert client.post(path, json=dict(payload, stage="RECEIVED")).status_code == 409
        assert client.post(path, json=payload).status_code == 200
        assert client.post(path, json=payload).status_code == 200
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with psycopg.connect(**roles[0][0]) as db:
                db.execute(sql.SQL("DELETE FROM {}.return_history").format(first))
    finally:
        app.dependency_overrides.pop(authorize_staff)


def check_refund(access, staff, order, repo):
    from orders.api.schemas import RefundUpdate
    from orders.services.refunds import record_refund

    refund_id = repo.execute("SELECT id FROM {schema}.cod_refunds", ()).fetchone()["id"]

    def action(stage, actor=staff, **fields):
        record_refund(access, refund_id, actor, RefundUpdate(stage=stage, **fields))

    with pytest.raises(PurchaseConflict):
        action("COMPLETED", reference="test-100")
    action("APPROVED")
    action("APPROVED")

    def claim(actor):
        try:
            action("PROCESSING", actor)
            return actor
        except PurchaseConflict:
            return None

    with ThreadPoolExecutor(max_workers=3) as pool:
        winner, = filter(None, pool.map(claim, [uuid4() for _ in range(3)]))
    with pytest.raises(PurchaseConflict):
        action("COMPLETED", reference="test-100")
    action("COMPLETED", winner, reference="test-100")
    action("COMPLETED", winner, reference="test-100")
    with pytest.raises(PurchaseConflict):
        action("COMPLETED", winner, reference="test-101")
    assert not repo.customer_orders("other", order, None, 1, "", 0, False)
    requests = repo.customer_orders("buyer", order, None, 1, "", 0, False)[0]["requests"]
    refund = next(r["refund"] for r in requests if r["sku"] == "A")
    assert refund["reference"] == "test-100"
    assert [e["stage"] for e in refund["history"]] == ["PENDING", "APPROVED", "PROCESSING", "COMPLETED"]
