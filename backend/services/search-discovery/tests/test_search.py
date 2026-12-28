import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from search_discovery.core.security import Tenant
from search_discovery.main import app
from search_discovery.migrations.runner import migrate
from search_discovery.domain import ChangePage
from search_discovery.repositories.database import ReaderPool, connect
from search_discovery.services.sync import sync, verify
from search_discovery.repositories.index import rebuild

client = TestClient(app)
path = "/api/v1/search/products"
key = uuid4().hex


def headers(tenant, **changes):
    claims = dict(iss="platform-control-plane", aud="search-api", iat=int(time.time()),
                  exp=int(time.time()) + 120, tenant_id=str(tenant.id), channel="storefront",
                  hostname="tenant.invalid", database_name=tenant.database, schema_name="search",
                  runtime_role=tenant.role("rt"), secret_reference="local-volume://" + tenant.secret_file)
    return {"X-Tenant-Context": jwt.encode({**claims, **changes}, key, algorithm="HS256")}


@pytest.fixture(autouse=True)
def config(monkeypatch, tmp_path):
    monkeypatch.setenv("TENANT_CONTEXT_SIGNING_SECRET", key)
    monkeypatch.setenv("PROVISIONED_SECRETS_DIR", str(tmp_path))


def test_access_boundary():
    tenant = Tenant(uuid4(), f"{uuid4()}.json")
    for change in [{"channel": "tenant_admin"}, {"aud": "catalogue-api"}, {"exp": 1},
                   {"tenant_id": str(uuid4())}, {"schema_name": "orders"},
                   {"runtime_role": tenant.role("mg")}, {"secret_reference": "../other"}]:
        assert client.get(path, params={"q": "test"}, headers=headers(tenant, **change)).status_code == 403
    assert client.get(path, params={"q": "test"}).status_code == 403
    for extra in [{"tenant_id": str(tenant.id)}, {"limit": 501}, {"cursor": "bad"}, {"q": "!|:*"}]:
        response = client.get(path, params={"q": "test", **extra}, headers=headers(tenant))
        assert response.status_code == 422


@pytest.fixture
def provision(monkeypatch, tmp_path):
    # Only run against a fresh disposable cluster. The container is destroyed after this suite.
    url = os.getenv("SEARCH_TEST_CLUSTER")
    if not url:
        pytest.skip("Disposable PostgreSQL required")
    address = conninfo_to_dict(url)
    monkeypatch.setenv("SEARCH_DB_HOST", address["host"])
    monkeypatch.setenv("SEARCH_DB_PORT", address.get("port", "5432"))
    monkeypatch.setenv("SEARCH_DB_SSLMODE", "disable")

    def create():
        tenant = Tenant(uuid4(), f"{uuid4()}.json")
        credentials = {}
        database = sql.Identifier(tenant.database)
        with psycopg.connect(url, autocommit=True) as db:
            db.execute(sql.SQL("CREATE DATABASE {}").format(database))
            db.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(database))
            for suffix, field in [("mg", "migrator_password"), ("rt", "runtime_password")]:
                role = sql.Identifier(tenant.role(suffix))
                credentials[field] = uuid4().hex
                db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    role, sql.Literal(credentials[field])))
                db.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(database, role))
        with psycopg.connect(url, dbname=tenant.database) as db:
            db.execute(sql.SQL("CREATE SCHEMA search AUTHORIZATION {}").format(
                sql.Identifier(tenant.role("mg"))))
        (tmp_path / tenant.secret_file).write_text(json.dumps(credentials))
        migrate(tenant)
        return tenant
    return create


def record(tenant, name, **extra):
    return json.dumps(dict(tenant_id=str(tenant.id), id=str(uuid4()), name=name, sku=uuid4().hex,
                           published=True, category="care", manufacturer="Maker", dosage_form="Gel") | extra)


def test_isolated_rebuild_and_ranking(provision):
    a, b = provision(), provision()
    migrate(a)
    def get(tenant, **params):
        return client.get(path, params={"q": "sample", **params}, headers=headers(tenant))

    assert get(a).status_code == 503
    rebuild(a, 1, 4, [record(a, "Sample care"), record(a, "Sample", sku="CODE-7"),
                      record(a, "Other", ingredients=[{"name": "Sample", "strength": "5 mg"}]),
                      record(a, "Sample draft", published=False)])
    rebuild(b, 1, 1, [record(b, "Sample B")])
    assert [i["name"] for i in get(b).json()["items"]] == ["Sample B"]
    result = get(a, limit=1).json()
    assert result["items"][0]["name"] == "Sample"
    cursor = result["next_cursor"]
    assert len(get(a, cursor=cursor).json()["items"]) == 2
    assert len(get(a, q="samp", manufacturer="maker", category="care", dosage_form="gel").json()["items"]) == 3
    assert get(a, q="sample", category="not-care").json()["items"] == []
    assert get(a, q="sample", dosage_form="Tablet").json()["items"] == []
    assert not get(a, manufacturer="unknown").json()["items"]
    assert get(a, q="CODE-7").json()["items"][0]["name"] == "Sample"
    assert get(a, q="sample 5 mg").json()["items"][0]["name"] == "Other"
    with pytest.raises(ValueError):
        rebuild(a, 2, 1, [record(b, "Sample wrong")])
    with pytest.raises(ValueError):
        rebuild(a, 2, 1, [])
    assert len(get(a).json()["items"]) == 3
    rebuild(a, 2, 0, [])
    rebuild(a, 1, 1, [record(a, "Sample old")])
    assert get(a, cursor=cursor).status_code == 409
    assert not get(a).json()["items"]
    with connect(a) as db:
        assert not db.execute("SELECT has_table_privilege('search.documents','INSERT') AS ok").fetchone()["ok"]
        assert not db.execute("SELECT has_database_privilege(%s,'CONNECT') AS ok", (b.database,)).fetchone()["ok"]


def test_scale(provision):
    count = int(os.getenv("SEARCH_TEST_VOLUME", "0"))
    if not count:
        pytest.skip("Set SEARCH_TEST_VOLUME for the volume test")
    tenant = provision()
    rebuild(tenant, 1, count, (record(tenant, f"Item {i}") for i in range(count)))
    for query in [f"Item {count - 1}", "item"]:
        start = time.perf_counter()
        result = client.get(path, params={"q": query}, headers=headers(tenant))
        print(query, round(1000 * (time.perf_counter() - start)), "ms")
        assert result.status_code == 200
        assert result.json()["items"]
        if query != "item":
            assert result.json()["items"][0]["name"] == query


def test_parallel_sync_and_resume(provision):
    a, b = provision(), provision()
    barrier = Barrier(2, timeout=5)
    products = {t: json.loads(record(t, "Sample")) for t in (a, b)}

    class Feed:
        def page(self, host, after):
            tenant = a if host == "a" else b
            product = products[tenant]
            if after == 0:
                barrier.wait()
                assert sync(tenant, host, self, 1)  # Session lock denies a competing worker.
            if after == 1 and tenant == a:
                raise TimeoutError
            return ChangePage.model_validate(dict(
                tenant_id=tenant.id, next_revision=after + 1, has_more=after == 0,
                changes=[dict(product_id=product["id"], revision=after + 1,
                              product=product if after == 0 else None)],
            ))

    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(sync, a, "a", Feed(), 2)
        second = pool.submit(sync, b, "b", Feed(), 2)
        with pytest.raises(TimeoutError):
            first.result()
        assert not second.result()
    with connect(b) as db:
        assert not db.execute("SELECT * FROM search.documents").fetchall()
    with connect(a) as db:
        assert db.execute("SELECT revision FROM search.index_state").fetchone()["revision"] == 1
        assert db.execute("SELECT name FROM search.documents").fetchone()["name"] == "Sample"

    class Resume:
        def page(self, host, after):
            product = products[a]
            return ChangePage.model_validate(dict(
                tenant_id=a.id, next_revision=5, has_more=False,
                changes=[dict(product_id=product["id"], revision=5, product=product)],
            ))

    products[a]["tenant_id"] = str(b.id)
    with pytest.raises(ValueError):
        sync(a, "a", Resume(), 1)
    products[a].update(tenant_id=str(a.id), name="Updated")
    assert not sync(a, "a", Resume(), 1)
    assert verify(a, "a", Resume()) == 1
    with pytest.raises(ValueError):
        sync(a, "a", Resume(), 1)

    pool = ReaderPool(1, 30)
    with pool.acquire(a) as db:
        with pytest.raises(psycopg.OperationalError), pool.acquire(b):
            pass
    with pool.acquire(a) as reused:
        assert reused is db
    with pool.acquire(b) as other:
        assert db.closed and other.info.dbname == b.database
    pool.close()
    assert other.closed

    shared = ReaderPool(2, 30, per_tenant=1)
    with shared.acquire(a):
        with pytest.raises(psycopg.OperationalError), shared.acquire(a):
            pass
        with shared.acquire(b) as db:
            assert db.info.dbname == b.database
    shared.close()
