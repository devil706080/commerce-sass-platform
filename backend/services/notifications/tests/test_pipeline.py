import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import uuid4

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from notifications.core.security import Tenant
from notifications.domain import Batch, Event
from notifications.main import app
from notifications.migrations.runner import migrate
from notifications.repositories import messages
from notifications.repositories.database import connect
from notifications.services.delivery import consume, dispatch
from notifications.workers import broker


def event(tenant):
    return Event(
        tenant_id=tenant.id,
        event_type="order.confirmed.v1",
        event_id=uuid4(),
        occurred_at=datetime.now(UTC),
        recipient_id=uuid4(),
        aggregate_id=uuid4(),
        correlation_id=uuid4(),
        causation_id=uuid4(),
        audience="customer",
    )


@pytest.fixture
def tenant(tmp_path, monkeypatch):
    monkeypatch.setenv("PROVISIONED_SECRETS_DIR", str(tmp_path))
    t = Tenant(uuid4(), str(uuid4()) + ".json")
    secret = {"migrator_password": uuid4().hex, "runtime_password": uuid4().hex}
    (tmp_path / t.secret_file).write_text(json.dumps(secret))
    with psycopg.connect(os.environ["NOTIFICATIONS_TEST_DSN"], autocommit=True) as db:
        name = sql.Identifier(t.database)
        db.execute(sql.SQL("CREATE DATABASE {}").format(name))
        db.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(name))
        for role, key in [("mg", "migrator_password"), ("rt", "runtime_password")]:
            ident = sql.Identifier(t.role(role))
            db.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(ident, sql.Literal(secret[key]))
            )
            db.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(name, ident))
    with psycopg.connect(os.environ["NOTIFICATIONS_TEST_DSN"], dbname=t.database) as db:
        db.execute(
            sql.SQL("CREATE SCHEMA notifications AUTHORIZATION {}").format(
                sql.Identifier(t.role("mg"))
            )
        )
        db.execute(
            sql.SQL("GRANT USAGE ON SCHEMA notifications TO {}").format(
                sql.Identifier(t.role("rt"))
            )
        )
    migrate(t)
    migrate(t)
    return t


def test_intake(tenant, monkeypatch):
    token = uuid4().hex
    key = uuid4().hex
    monkeypatch.setenv("NOTIFICATIONS_ORDERS_TOKEN", token)
    monkeypatch.setenv("TENANT_CONTEXT_SIGNING_SECRET", key)
    now = int(datetime.now(UTC).timestamp())
    claims = {
        "tenant_id": str(tenant.id),
        "hostname": "test.invalid",
        "database_name": tenant.database,
        "schema_name": "notifications",
        "runtime_role": tenant.role("rt"),
        "secret_reference": "local-volume://" + tenant.secret_file,
        "channel": "storefront",
        "iat": now,
        "exp": now + 60,
        "iss": "platform-control-plane",
        "aud": "notifications-api",
    }
    client = TestClient(app)
    payload = event(tenant).model_dump(mode="json")
    path = "/_internal/v1/events"
    assert client.post(path, json=payload).status_code == 401

    def post(body, **changes):
        return client.post(
            path,
            json=body,
            headers={
                "Authorization": "Bearer " + token,
                "X-Tenant-Context": jwt.encode(claims | changes, key, algorithm="HS256"),
            },
        )

    assert post([]).status_code == 422
    assert post([payload, payload | {"tenant_id": str(uuid4())}]).status_code == 403
    for changes in [
        {"exp": now - 1},
        {"aud": "orders-api"},
        {"runtime_role": "postgres"},
        {"schema_name": "orders"},
    ]:
        assert post(payload, **changes).status_code == 403
    assert post(payload | {"tenant_id": str(uuid4())}).status_code == 403
    assert post(payload | {"email": "private"}).status_code == 422
    assert post(payload).json() == {"accepted": True, "duplicate": False}
    assert post([payload, payload]).json()["duplicate"]
    assert (
        post(
            [payload | {"event_id": str(uuid4())}, payload | {"aggregate_id": str(uuid4())}]
        ).status_code
        == 409
    )
    assert post(payload).json()["duplicate"]
    assert post(payload | {"aggregate_id": str(uuid4())}).status_code == 409
    directory = Mock()
    directory.resolve.return_value = tenant
    host = claims["hostname"]
    pub = broker.connection()
    sub = broker.connection()
    try:
        channel = broker.channel(pub)
        channel.confirm_delivery()
        consumer = broker.channel(sub)
        with ThreadPoolExecutor(max_workers=1) as pool:
            running = pool.submit(broker.receive, consumer, directory, 3)
            try:
                channel.basic_publish(exchange="", routing_key=broker.QUEUE, body=b"invalid")
                assert dispatch(
                    tenant, host, lambda batch: broker.publish(channel, batch), 10, 3, 60
                )
                for _ in range(100):
                    with connect(tenant) as db:
                        delivered = db.execute(
                            "SELECT count(*) n FROM notifications.messages WHERE delivered_at IS NOT NULL"
                        ).fetchone()["n"]
                    dead = channel.queue_declare(
                        queue=broker.DEAD, passive=True
                    ).method.message_count
                    if delivered == 1 and dead:
                        break
                    time.sleep(0.05)
                assert delivered == 1 and dead
                directory.resolve.assert_called_once_with(host)
            finally:
                sub.add_callback_threadsafe(consumer.stop_consuming)
                running.result(timeout=5)
    finally:
        sub.close()
        pub.close()
    with pytest.raises(psycopg.errors.InsufficientPrivilege), connect(tenant) as db:
        db.execute("DELETE FROM notifications.messages")


def test_outage_recovery(tenant, monkeypatch):
    e = event(tenant)
    with connect(tenant) as db:
        messages.enqueue(db, e)
    with pytest.raises(ConnectionError):
        dispatch(tenant, "test.invalid", Mock(side_effect=ConnectionError), 1, 2, 120)
    batches = []

    def send():
        assert dispatch(tenant, "test.invalid", batches.append, 1, 2, 120)
        return batches[-1]

    lost = send()
    with connect(tenant) as db:
        db.execute("UPDATE notifications.messages SET available_at=now()")
    assert not dispatch(tenant, "test.invalid", batches.append, 1, 2, 120)
    assert consume(lost, tenant, 2) == 0
    with connect(tenant) as db:
        db.execute("UPDATE notifications.messages SET available_at=now()")
    job = send()
    with pytest.raises(ValueError):
        consume(job.model_copy(update={"tenant_id": uuid4()}), tenant, 2)
    with monkeypatch.context() as m:
        m.setattr(messages, "deliver", Mock(side_effect=RuntimeError))
        with pytest.raises(RuntimeError):
            consume(job, tenant, 2)
    with connect(tenant) as db:
        assert messages.replay(db, e.event_id, e.recipient_id, e.audience) == 1
        assert messages.replay(db, e.event_id, e.recipient_id, e.audience) == 0
    job = send()
    assert consume(job, tenant, 2) == 1
    assert consume(job, tenant, 2) == 0


def test_rabbit_parallel_delivery(tenant):
    with connect(tenant) as db:
        for _ in range(200):
            messages.enqueue(db, event(tenant))

    def reserve(_):
        with connect(tenant) as db:
            return Batch(
                tenant_id=tenant.id, hostname="test.invalid", lease=messages.claim(db, 25, 120)
            )

    with ThreadPoolExecutor(max_workers=8) as pool:
        jobs = list(pool.map(reserve, range(8)))
        assert len(set(jobs)) == 8
        conn = broker.connection()
        try:
            ch = broker.channel(conn)
            ch.confirm_delivery()
            for job in jobs:
                broker.publish(ch, job)

            def get():
                method, _, body = ch.basic_get(broker.QUEUE)
                assert method
                return method.delivery_tag, Batch.model_validate_json(body)

            deliveries = [get() for _ in jobs]

            def process(pair):
                return consume(pair[1], tenant, 2)

            assert sum(pool.map(process, deliveries)) == 200
            ch.basic_nack(deliveries[0][0], requeue=True)
            for tag, _ in deliveries[1:]:
                ch.basic_ack(tag)
            tag, again = get()
            assert consume(again, tenant, 2) == 0
            ch.basic_ack(tag)
        finally:
            conn.close()


def test_queue_capacity(tenant):
    with connect(tenant) as db:
        for _ in range(6):
            messages.enqueue(db, event(tenant))
    jobs = []
    for _ in range(4):
        assert dispatch(tenant, "test.invalid", jobs.append, 1, 3, 120)
    assert not dispatch(tenant, "test.invalid", jobs.append, 1, 3, 120)
    assert consume(jobs[0], tenant, 3) == 1
    assert dispatch(tenant, "test.invalid", jobs.append, 1, 3, 120)


def test_inbox_boundaries(tenant, monkeypatch):
    import httpx
    from httpx import Request, Response

    key = uuid4().hex
    monkeypatch.setenv("TENANT_CONTEXT_SIGNING_SECRET", key)
    monkeypatch.setenv("IDENTITY_API_INTERNAL_URL", "http://identity.invalid")
    now = int(time.time())
    recipient = uuid4()
    other = uuid4()
    member = {
        "tenant_id": str(tenant.id),
        "customer_id": str(recipient),
        "membership": {"role": "TENANT_ADMIN", "status": "ACTIVE", "principal_id": str(recipient)},
    }

    def identity(url, **kwargs):
        assert kwargs["headers"]["X-Tenant-Context"] == "identity"
        return Response(200, json=member, request=Request("GET", url))

    monkeypatch.setattr(httpx, "get", identity)

    def headers(channel):
        token = jwt.encode(
            {
                "tenant_id": str(tenant.id),
                "hostname": "shop.invalid",
                "database_name": tenant.database,
                "runtime_role": tenant.role("rt"),
                "schema_name": "notifications",
                "secret_reference": "local-volume://" + tenant.secret_file,
                "channel": channel,
                "iat": now,
                "exp": now + 60,
                "iss": "platform-control-plane",
                "aud": "notifications-api",
            },
            key,
            algorithm="HS256",
        )
        return {
            "Authorization": "Bearer test",
            "X-Identity-Context": "identity",
            "X-Tenant-Context": token,
        }

    client = TestClient(app)
    url = "/api/v1/inbox/storefront"
    staff = "/api/v1/inbox/tenant_admin"
    auth = headers("storefront")
    admin = headers("tenant_admin")
    assert client.get(url).status_code == 401
    assert client.get(staff, headers=auth).status_code == 403
    with connect(tenant) as db:
        for i in range(17):
            item = event(tenant).model_copy(
                update={
                    "recipient_id": other if i == 12 else recipient,
                    "audience": "staff" if i >= 13 else "customer",
                    "event_type": {
                        14: "order.packed.v1",
                        15: "order.out_for_delivery.v1",
                        16: "order.delivered.v1",
                    }.get(i, "order.confirmed.v1"),
                }
            )
            if i == 12:
                foreign = item.event_id
            messages.enqueue(db, item)
        messages.deliver(db, messages.claim(db, 20, 120))
        pending = event(tenant).model_copy(update={"recipient_id": recipient})
        messages.enqueue(db, pending)
    first = client.get(url, headers=auth).json()
    assert first["unread"] == 12 and len(first["items"]) == 10
    second = client.get(url, headers=auth, params={"cursor": first["next_cursor"]}).json()
    assert len({x["event_id"] for x in first["items"] + second["items"]}) == 12
    assert second["next_cursor"] is None
    for excluded in [foreign, pending.event_id, item.event_id]:
        assert (
            client.post(url + "/read", headers=auth, params={"event_id": excluded}).status_code
            == 404
        )
        assert client.get(url, headers=auth, params={"cursor": excluded}).status_code == 404
    for _ in range(2):
        assert (
            client.post(
                url + "/read", headers=auth, params={"event_id": first["items"][0]["event_id"]}
            ).json()["unread"]
            == 11
        )
    assert client.post(url + "/read-all", headers=auth).json()["unread"] == 0
    assert len(client.get(staff, headers=admin).json()["items"]) == 1
    assert client.get(staff + "/unread", headers=admin).json()["unread"] == 1
    member["customer_id"] = str(other)
    assert client.get(url + "/unread", headers=auth).json()["unread"] == 1
    member["membership"]["status"] = "REVOKED"
    assert client.get(staff, headers=admin).status_code == 403
    member["tenant_id"] = str(uuid4())
    assert client.get(url, headers=auth).status_code == 403
