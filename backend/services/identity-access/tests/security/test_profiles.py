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
    settings = Settings(schema_name=schema, oidc_issuer="issuer", tenant_id=uuid4(),
                        notification_lookup_token=uuid4().hex, oidc_jwks_url="https://example.test/keys")
    monkeypatch.setattr(Settings, "database_url", lambda _: dsn)
    from dataclasses import replace
    settings = replace(settings, google_enabled=True, storefront_client="shop")
    app = create_app(settings)
    subject = "first"

    def tenant(request: Request):
        request.state.tenant_settings = settings
        return settings

    def customer():
        return AuthenticatedIdentity(issuer="issuer", subject=subject, email="a@example.test",
                                     display_name=None, realm_roles=("customer",))

    app.dependency_overrides[require_identity] = customer
    app.dependency_overrides[require_storefront_tenant] = tenant
    with psycopg.connect(dsn, autocommit=True) as db, TestClient(app) as client:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        db.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        db.execute("CREATE TABLE identity_schema_migrations(version int PRIMARY KEY)")
        for version in ["002", "003", "003", "004", "004"]:
            path = next(Path("/app/migrations").glob(version + "_*.sql"))
            db.execute(sql.SQL(path.read_text()).format(
                schema=sql.Identifier(schema), runtime_role=sql.Identifier(db.info.user)))
        db.execute("INSERT INTO customer_memberships(issuer,subject,email) VALUES "
                   "('issuer','first','a@example.test'),('issuer','second','b@example.test')")
        db.execute("CREATE TABLE staff_memberships(principal_id uuid,role text,status text)")
        staff = uuid4()
        db.execute("INSERT INTO staff_memberships VALUES (%s,'TENANT_ADMIN','ACTIVE'),"
                   "(gen_random_uuid(),'TENANT_OWNER','REVOKED')", (staff,))
        lookup = "/_internal/v1/notification-recipients"
        headers = {"Authorization": "Bearer " + settings.notification_lookup_token}
        assert client.post(lookup, json=["first"]).status_code == 403
        targets = client.post(lookup, headers=headers, json=["first", "missing"]).json()
        assert targets["tenant_id"] == str(settings.tenant_id)
        assert targets["staff"] == [str(staff)]
        assert list(targets["customers"]) == ["first"]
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
        path = "/api/v1/customers/me"
        google = replace(customer(), client_id="shop", provider="google", subject="new", email="new@example.test")
        for invalid in [customer(), replace(google, client_id="admin"), replace(google, provider=None),
                        replace(google, realm_roles=())]:
            app.dependency_overrides[require_identity] = lambda: invalid
            assert client.post(path).status_code == 403
        app.dependency_overrides[require_identity] = lambda: google
        assert client.get(path).status_code == 403
        result = client.post(path).json()
        assert result["subject"] == "new"
        assert customers.sign_in_method("new@example.test") == "google"
        assert customers.sign_in_method("unknown@example.test") == "create"
        assert client.post(path).json()["customer_id"] == result["customer_id"]
        settings = replace(settings, email_signup=True)
        email_user = replace(google, provider=None, subject="email-user", email="buyer@example.test")
        app.dependency_overrides[require_identity] = lambda: email_user
        assert client.get(path).status_code == 403
        result = client.post(path).json()
        assert result["subject"] == "email-user"
        assert customers.sign_in_method("buyer@example.test") == "email"
        assert client.post(path).json()["customer_id"] == result["customer_id"]
        for invalid in [replace(email_user, client_id="admin"), replace(email_user, provider="other"),
                        replace(email_user, realm_roles=("customer", "tenant-admin"))]:
            app.dependency_overrides[require_identity] = lambda: invalid
            assert client.post(path).status_code == 403
        app.dependency_overrides[require_identity] = lambda: email_user
        db.execute("UPDATE customer_memberships SET status='REVOKED'")
        assert client.post(path).status_code == 403
        assert customers.sign_in_method("buyer@example.test") == "unavailable"
        app.dependency_overrides[require_identity] = customer
        assert client.get(profile).status_code == 403
        assert client.post(addresses, json=data).status_code == 403
