import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from psycopg import sql

from identity_access.api.dependencies import require_storefront_tenant
from identity_access.config.settings import Settings
from identity_access.core.security import require_identity
from identity_access.domain.models import AuthenticatedIdentity
from identity_access.main import create_app


@pytest.mark.skipif(not os.getenv("IDENTITY_TEST_DSN"), reason="Disposable PostgreSQL required")
def test_customer_profile_and_address_ownership(monkeypatch):
    dsn = os.environ["IDENTITY_TEST_DSN"]
    schema = "profile_" + uuid4().hex
    settings = Settings(schema_name=schema, oidc_jwks_url="https://example.test/keys")
    monkeypatch.setattr(Settings, "database_url", lambda _: dsn)
    app = create_app(settings)
    subject = "first"

    def tenant(request: Request):
        request.state.tenant_settings = settings

    def customer():
        return AuthenticatedIdentity(issuer="issuer", subject=subject, email="a@example.test",
                                     display_name=None, realm_roles=("customer",))

    app.dependency_overrides[require_identity] = customer
    app.dependency_overrides[require_storefront_tenant] = tenant
    with psycopg.connect(dsn, autocommit=True) as db, TestClient(app) as client:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        db.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        db.execute("CREATE TABLE identity_schema_migrations(version int PRIMARY KEY)")
        for version in ["002", "003", "003"]:
            path = next(Path("/app/migrations").glob(version + "_*.sql"))
            db.execute(sql.SQL(path.read_text()).format(
                schema=sql.Identifier(schema), runtime_role=sql.Identifier(db.info.user)))
        db.execute("INSERT INTO customer_memberships(issuer,subject,email) VALUES "
                   "('issuer','first','a@example.test'),('issuer','second','b@example.test')")
        base = "/api/v1/customers/me/"
        profile, addresses = base + "profile", base + "addresses"
        assert client.put(profile, json={"name": "Test", "phone": "+123456789"}).json()["name"] == "Test"
        assert client.put(profile, json={"name": "Test", "email": "other"}).status_code == 422
        data = {"label": "Home", "address": {"recipient": "Test", "address_line": "Example",
                "city": "City", "region": "Region", "country_code": "IN", "postal_code": "123456"}}
        first = client.post(addresses, json=data).json()["addresses"][0]
        assert first["is_default"]
        second = client.post(addresses, json={**data, "is_default": True, "label": "Work"}).json()["addresses"]
        assert [item["is_default"] for item in second] == [True, False]
        target = addresses + "/" + second[0]["id"]
        subject = "second"
        assert client.get(profile).json()["addresses"] == []
        assert client.put(target, json={**data, "is_default": True}).status_code == 404
        assert client.delete(target).status_code == 404
        subject = "first"
        assert client.put(target, json=data).json()["addresses"][0]["label"] == "Home"
        assert client.delete(target).json()["addresses"] == [first]
        from identity_access.repositories.postgres import IdentityRepository

        customers = IdentityRepository(settings)
        rows = customers.lookup_customers("issuer", ["first", "missing"])
        assert [row["subject"] for row in rows] == ["first"]
        assert customers.lookup_customers("other", ["first"]) == []
        db.execute("UPDATE customer_memberships SET status='REVOKED'")
        assert client.get(profile).status_code == 403
        assert client.post(addresses, json=data).status_code == 403
