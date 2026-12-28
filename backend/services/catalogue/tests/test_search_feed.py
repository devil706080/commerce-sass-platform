import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import sql

from catalogue.api.routes import search_feed
from catalogue.config.settings import Settings
from catalogue.repositories.search_feed import read_changes
from test_tenant_context import SIGNING_SECRET, context_token


def test_feed_requires_service_and_matching_signed_storefront(tmp_path, monkeypatch):
    key = uuid4().hex
    tenant = uuid4()
    db = f"t_{tenant.hex}"
    app = FastAPI()
    app.state.settings = Settings(
        None, "catfx", tenant_context_signing_secret=SIGNING_SECRET,
        provisioned_secrets_dir=tmp_path, search_feed_token=key,
    )
    app.include_router(search_feed.router)
    filename = f"{uuid4()}.json"
    (tmp_path / filename).write_text('{"runtime_password":"test"}')
    client = TestClient(app)
    path = "/_internal/v1/search/changes"
    headers = {"Authorization": f"Bearer {key}"}
    assert client.get(path).status_code == 403
    assert client.get(path, headers=headers).status_code == 404
    headers["X-Tenant-Context"] = context_token(str(tenant), db, filename)
    assert client.get(path, headers=headers).status_code == 401
    headers["X-Tenant-Context"] = context_token(str(uuid4()), db, filename, channel="storefront")
    assert client.get(path, headers=headers).status_code == 403
    headers["X-Tenant-Context"] = context_token(str(tenant), db, filename, channel="storefront")
    monkeypatch.setattr(search_feed, "read_changes", lambda _, tid, a, n: {"tenant": tid})
    assert client.get(path, headers=headers).json() == {"tenant": str(tenant)}
    for query in ("limit=251", "after=-1"):
        assert client.get(f"{path}?{query}", headers=headers).status_code == 422


@pytest.mark.skipif(not os.getenv("CATALOGUE_TEST_DATABASE_URL"), reason="Disposable PostgreSQL only")
def test_change_capture_and_replay():
    dsn = os.environ["CATALOGUE_TEST_DATABASE_URL"]
    tenant = uuid4()
    schema = f"test_{tenant.hex}"
    runtime = f"{schema}_rt"
    settings = Settings(dsn, schema)
    migrations = Path(__file__).parents[1] / "migrations"
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute(f"CREATE SCHEMA {schema}")
        db.execute(f"CREATE ROLE {runtime}")
        db.execute(f"SET search_path TO {schema}")
        db.execute("""CREATE TABLE categories(id int PRIMARY KEY, slug text);
            CREATE TABLE product_categories(product_id uuid PRIMARY KEY, category_id int);
            INSERT INTO categories VALUES (1,'care'),(2,'wellness')""")
        for version in ("001", "002", "003", "004", "004"):
            statement = next(migrations.glob(f"{version}_*.sql")).read_text()
            with db.transaction():
                db.execute(sql.SQL(statement).format(
                    schema=sql.Identifier(schema), runtime=sql.Identifier(runtime)
                ))
            if version == "003":
                db.execute("""WITH added AS (
                    INSERT INTO products (name,sku,price_cents,published,product_type)
                    SELECT 'Test', i::text, 1, true, 'general' FROM generate_series(1,3) i
                    RETURNING id)
                    INSERT INTO product_categories SELECT id,1 FROM added""")

        def page(after=0, limit=10):
            return read_changes(settings, tenant, after, limit)

        first = page(limit=2)
        assert first["has_more"] and first == page(limit=2)
        assert len(page(first["next_revision"])["changes"]) == 1
        assert all(row["product"]["tenant_id"] == tenant for row in first["changes"])
        with db.transaction(force_rollback=True):
            db.execute("UPDATE products SET published=false")
        assert page(3)["changes"] == []
        db.execute("UPDATE categories SET slug='new' WHERE id=1")
        assert [c["product"]["category"] for c in page(3)["changes"]] == ["new"] * 3
        db.execute("UPDATE products SET name='Edited' WHERE sku='1'")
        db.execute("UPDATE product_categories SET category_id=2 WHERE product_id="
                   "(SELECT id FROM products WHERE sku='1')")
        db.execute("UPDATE products SET published=false WHERE sku='2'")
        db.execute("DELETE FROM products WHERE sku='3'")
        changes = page(6)["changes"]
        assert len(changes) == 3
        assert changes[0]["product"]["name"] == "Edited"
        assert changes[0]["product"]["category"] == "wellness"
        assert [c["product"] for c in changes[1:]] == [None, None]
        db.execute("UPDATE products SET published=true WHERE sku='2'")
        assert page(changes[-1]["revision"])["changes"][0]["product"]["sku"] == "2"
        assert not db.execute("SELECT has_table_privilege(%s,'search_changes','UPDATE')",
                              (runtime,)).fetchone()[0]

        volume = int(os.getenv("CATALOGUE_TEST_VOLUME", "0"))
        if volume >= 501:
            with db.transaction():
                db.execute("""WITH added AS (
                    INSERT INTO products (name,sku,price_cents,published,product_type)
                    SELECT 'Load sample', 'sample-' || i, 1, true, 'general'
                    FROM generate_series(1,%s) i RETURNING id)
                    INSERT INTO product_categories SELECT id,1 FROM added""", (volume,))
            db.execute("ANALYZE search_changes")
            latest = db.execute("SELECT max(revision) FROM search_changes").fetchone()[0]
            # Coalescing leaves gaps, so start at a real revision near the tail.
            start = db.execute(
                "SELECT revision FROM search_changes ORDER BY revision DESC OFFSET 500 LIMIT 1"
            ).fetchone()[0]
            tail = page(start, 250)
            assert len(tail["changes"]) == 250 and tail["has_more"]
            end = page(tail["next_revision"], 250)
            assert len(end["changes"]) == 250 and not end["has_more"]
            assert end["next_revision"] == latest
            assert not page(latest)["changes"]
            print(f"Verified bounded feed after {volume} product inserts")
