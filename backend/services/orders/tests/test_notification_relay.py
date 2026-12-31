import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

from orders.core.security import SecurityError
from orders.repositories.relay import RelayRepository
from orders.services.notifications import envelopes


def test_recipient_scope():
    tenant, buyer, staff = map(str, (uuid4(), uuid4(), uuid4()))
    row = dict(subject="private", id=uuid4(), order_id=uuid4(), created_at=datetime.now(UTC),
               event_type="order.confirmed.v1")
    targets = {"tenant_id": tenant, "customers": {"private": buyer}, "staff": [staff]}
    batch = list(envelopes(tenant, [row], targets))
    assert [(x["audience"], x["recipient_id"]) for x in batch] == [("staff", staff), ("customer", buyer)]
    assert "private" not in str(batch)
    assert batch == list(envelopes(tenant, [row], targets))
    with pytest.raises(SecurityError):
        list(envelopes(str(uuid4()), [row], targets))
    for stage in ("packed", "out_for_delivery", "delivered"):
        update = row | {"event_type": f"order.{stage}.v1"}
        assert [item["audience"] for item in envelopes(tenant, [update], targets)] == ["customer"]
    targets["customers"].clear()
    assert list(envelopes(tenant, [row], targets)) == batch[:1]


@pytest.mark.skipif(not os.getenv("ORDERS_TEST_DSN"), reason="Disposable Postgres required")
def test_relay():
    name = "relay_" + uuid4().hex
    with psycopg.connect(os.environ["ORDERS_TEST_DSN"], row_factory=dict_row) as db:
        schema = sql.Identifier(name)
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        for source in sorted(Path("migrations").glob("*.sql")):
            db.execute(sql.SQL(source.read_text()).format(schema=schema, runtime_role=sql.Identifier(db.info.user)))
        repo = RelayRepository(db, name)
        order = repo.create(uuid4(), {"customer_subject": "buyer", "payment_method": "COD", "lines": [{"sku":"one","name":"First"},{"sku":"two","name":"Second"}]}, uuid4(), "tenant")["id"]
        assert repo.claim(uuid4(), 50) == []
        for _ in range(2):
            repo.confirm_cod(order, "tenant")
        first = uuid4()
        rows = repo.claim(first, 50)
        assert [r["event_type"] for r in rows] == ["order.confirmed.v1"]
        ids = [rows[0]["id"]]
        assert not repo.claim(uuid4(), 50)
        assert repo.finish(first, ids, False) == 1
        assert not repo.claim(uuid4(), 50)
        repo.execute("UPDATE {schema}.outbox SET notification_due=now(),notification_attempts=19 WHERE id=%s", (ids[0],))
        second = uuid4()
        assert repo.claim(second, 50)[0]["subject"] == "buyer"
        assert not repo.finish(first, ids, True)
        assert repo.finish(second, ids, False)
        assert repo.replay(ids[0]) == 1
        assert repo.replay(ids[0]) == 0
        assert repo.claim(first, 50)
        assert repo.finish(first, ids, True)
        assert not repo.claim(first, 50)
        for sku in ["one", "two"]:
            repo.emit(order, "return.requested.v1", sku)
        returns = [item["id"] for item in repo.claim(first, 50)]
        assert len(returns) == 2
        assert repo.notification_products(ids + returns, "someone-else") == {}
        assert repo.notification_products(ids, "buyer")[ids[0]] == {"name": "First", "more": 1}
        assert repo.notification_products(returns, None)[returns[1]] == {"name": "Second", "more": 0}
        assert repo.list_orders(None, 1, order_id=uuid4()) == []
        assert repo.list_orders(None, 1, order_id=order)[0]["id"] == order
        db.rollback()


@pytest.mark.skipif(not os.getenv("ORDERS_TEST_DSN"), reason="Disposable Postgres required")
def test_dispatch_after_lost_ack(monkeypatch):
    from unittest.mock import Mock

    import httpx

    from orders.services.notifications import NotificationClient
    from orders.workers.notifications import dispatch

    dsn = os.environ["ORDERS_TEST_DSN"]
    tenant, staff, buyer = (str(uuid4()) for _ in range(3))
    name = "dispatch_" + uuid4().hex
    monkeypatch.setattr("orders.workers.notifications.RelayRepository",
                        lambda db, _: RelayRepository(db, name))
    with psycopg.connect(dsn, row_factory=dict_row) as db:
        schema = sql.Identifier(name)
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        for source in sorted(Path("migrations").glob("*.sql")):
            db.execute(sql.SQL(source.read_text()).format(schema=schema, runtime_role=sql.Identifier(db.info.user)))
        repo = RelayRepository(db, name)
        order = repo.create(uuid4(), {"customer_subject": "buyer", "payment_method": "COD", "lines": [{"sku":"one","name":"First"},{"sku":"two","name":"Second"}]}, uuid4(), tenant)["id"]
        repo.confirm_cod(order, tenant)
        db.commit()
        client = Mock()
        client.resolve.return_value = tenant, {"conninfo": dsn}
        client.recipients.return_value = {"tenant_id": tenant, "customers": {"buyer": buyer}, "staff": [staff]}
        client.send.side_effect = lambda *args: NotificationClient.send(client, *args)
        client.intake = "https://notifications.test"
        client.client.post.side_effect = [httpx.ReadTimeout("ack lost"), httpx.Response(202, json={"accepted": True})]
        dispatch(client, "shop.test")
        assert repo.execute("UPDATE {schema}.outbox SET notification_due=now() WHERE notification_attempts=1 "
                            "AND published_at IS NULL", ()).rowcount == 1
        db.commit()
        dispatch(client, "shop.test")
        dispatch(client, "shop.test")
        first, second = client.client.post.call_args_list
        assert first.kwargs["json"] == second.kwargs["json"]
        assert {event["recipient_id"] for event in first.kwargs["json"]} == {buyer, staff}
        assert repo.execute("SELECT * FROM {schema}.outbox WHERE published_at IS NOT NULL", ()).rowcount == 1
        db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))
