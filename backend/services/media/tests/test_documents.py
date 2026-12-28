import os
from dataclasses import replace
from uuid import UUID, uuid4
import json

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from media.api.documents import reviews, router
from media.main import app as default_app
from media.migrations.documents import migrate
from test_storefront_content import SECRET, media_app, token

PATH = "/api/v1/customers/me/documents"


def headers(tenant, customer="customer"):
    return {
        "X-Tenant-Context": token(tenant, prescription_management=True),
        "X-Identity-Context": token(tenant, aud="identity-storefront-api"),
        "Authorization": f"Bearer {customer}",
        "Idempotency-Key": str(uuid4()),
        "Content-Type": "image/webp",
    }


def test_private_routes_off_by_default():
    assert PATH not in default_app.openapi()["paths"]


@pytest.mark.parametrize("claim", [{}, *[
    {"prescription_management": value} for value in (False, None, 1, "true")
]])
def test_private_documents_require_explicit_clearance(media_app, monkeypatch, claim):
    app, tenant, _, _, _ = media_app
    app.include_router(router)
    app.state.settings = replace(
        app.state.settings, private_documents=True, identity_url="http://identity", issuer="issuer"
    )
    monkeypatch.setattr(
        "media.core.customer.customer_subject",
        lambda *args: pytest.fail("Denied requests must stop before the Identity call"),
    )
    request = headers(tenant) | {
        "X-Tenant-Context": token(tenant, **claim),
        "X-Prescription-Management": "true",
    }
    route = f"{PATH}/{uuid4()}"
    with TestClient(app) as client:
        assert client.post(PATH, headers=request, content=b"data").status_code == 404
        assert client.get(route + "/content", headers=request).status_code == 404
        assert client.delete(route, headers=request).status_code == 404


def test_document_context_must_match_before_access(media_app, monkeypatch):
    app, tenant, other, _, _ = media_app
    app.include_router(router)
    app.state.settings = replace(
        app.state.settings, private_documents=True, identity_url="http://identity", issuer="issuer"
    )
    with TestClient(app) as client:
        for override in [
            token(other, aud="identity-storefront-api"),
            token(tenant, aud="identity-storefront-api", hostname="other.example.test"),
            token(tenant, aud="identity-storefront-api", channel="tenant_admin"),
            token(tenant),
        ]:
            request = headers(tenant) | {"X-Identity-Context": override}
            assert client.post(PATH, headers=request, content=b"data").status_code in (401, 403)
        request = headers(tenant)
        del request["Authorization"]
        assert client.post(PATH, headers=request, content=b"data").status_code in (401, 403)
        monkeypatch.setattr("media.core.customer.customer_subject", lambda *args: "subject")
        request = headers(tenant)
        app.state.settings = replace(app.state.settings, max_upload_bytes=8)
        assert client.post(PATH, headers=request, content=b"oversized").status_code == 413
        assert client.post(PATH, headers=request, content=b"invalid").status_code == 422
        request["Content-Type"] = "text/html"
        assert client.post(PATH, headers=request, content=b"data").status_code == 415


@pytest.mark.skipif(not os.getenv("MEDIA_TEST_DATABASE_URL"), reason="Disposable PostgreSQL only")
def test_private_document_lifecycle(media_app, monkeypatch):
    app, a, b, asset, _ = media_app
    app.include_router(router)
    app.include_router(reviews)
    url = os.environ["MEDIA_TEST_DATABASE_URL"]
    conn = conninfo_to_dict(url)
    settings = replace(
        app.state.settings, private_documents=True, identity_url="http://identity",
        issuer="issuer", db_host=conn["host"], db_port=int(conn.get("port", 5432)),
    )
    app.state.settings = settings
    monkeypatch.setattr("media.migrations.documents.load_settings", lambda: settings)
    with psycopg.connect(url, autocommit=True) as db:
        for tenant in (a, b):
            name = f"t_{tenant.hex}"
            role = sql.Identifier(f"{name}_medfx_rt")
            db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            migrator = sql.Identifier(f"{name}_medfx_mg")
            db.execute(sql.SQL("CREATE ROLE {} LOGIN").format(role))
            db.execute(sql.SQL("CREATE ROLE {} LOGIN").format(migrator))
            db.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
            db.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(
                sql.Identifier(name), role, migrator
            ))
            with psycopg.connect(url, dbname=name) as service:
                service.execute(sql.SQL("CREATE SCHEMA medfx AUTHORIZATION {}").format(migrator))
                service.execute(sql.SQL("GRANT USAGE ON SCHEMA medfx TO {}").format(role))
            secret = settings.provisioned_secrets_dir / f"{tenant}.json"
            secret.write_text(json.dumps({"runtime_password": "test", "migrator_password": "test"}))
            migrate(tenant, tenant)
            migrate(tenant, tenant)

    def member(url, context, bearer, tenant):
        claims = jwt.decode(context, SECRET, algorithms=["HS256"], audience="identity-storefront-api")
        assert claims["tenant_id"] == tenant
        return bearer

    monkeypatch.setattr("media.core.customer.customer_subject", member)
    root = settings.storage_root / str(a)
    image = (root / f"{asset}.webp").read_bytes()
    with TestClient(app) as client:
        first = headers(a)
        result = client.post(PATH, content=image, headers=first)
        assert result.status_code == 201
        document = UUID(result.json()["id"])
        assert client.post(PATH, content=image, headers=first).json() == result.json()
        assert len(list((root / "private").iterdir())) == 1
        route = f"{PATH}/{document}"
        response = client.get(route + "/content", headers=first)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        assert response.content[:4] == b"RIFF"
        for denied in [headers(b), headers(a, "other")]:
            assert client.get(route + "/content", headers=denied).status_code == 404
            assert client.delete(route, headers=denied).status_code == 404
        public = f"/api/v1/store/media/{document}/content"
        assert client.get(public, headers=first).status_code == 404
        inbox = "/api/v1/admin/prescriptions"
        submissions = PATH + "/submissions"
        staff = {"role": "TENANT_ADMIN", "id": str(uuid4()), "status": "ACTIVE"}
        monkeypatch.setattr("media.core.customer.membership", lambda *args: {"membership": staff})

        def admin(t):
            return headers(t) | {
                "X-Tenant-Context": token(t, channel="tenant_admin", prescription_management=True),
                "X-Identity-Context": token(t, aud="identity-api", channel="tenant_admin"),
            }

        assert client.get(inbox, headers=first).status_code == 403
        assert client.get(inbox, headers=admin(a)).json()["items"] == []
        assert client.get(f"{inbox}/{document}/content", headers=admin(a)).status_code == 404
        assert client.post(submissions, headers=first, content=image).status_code == 409
        assert client.delete(route, headers=first).status_code == 204
        assert not list((root / "private").iterdir())
        assert client.get(route + "/content", headers=first).status_code == 404

        for decision in ("APPROVED", "REJECTED"):
            customer = headers(a)
            result = client.post(submissions, headers=customer, content=image)
            assert result.status_code == 201
            assert client.post(submissions, headers=customer, content=image).json() == result.json()
            item = result.json()["id"]
            review = f"{inbox}/{item}"
            assert client.delete(f"{PATH}/{item}", headers=customer).status_code == 404
            assert client.get(submissions, headers=headers(a, "other")).json()["items"] == []
            assert client.get(inbox, headers=admin(b)).json()["items"] == []
            assert client.get(review + "/content", headers=admin(b)).status_code == 404
            assert client.put(review + "/" + decision, headers=admin(b)).status_code == 409
            staff["role"] = "TENANT_OWNER"
            assert client.get(inbox, headers=admin(a)).status_code == 403
            staff["role"] = "VIEWER"
            assert client.get(inbox, headers=admin(a)).status_code == 403
            staff["role"] = "TENANT_ADMIN"
            staff["status"] = "SUSPENDED"
            assert client.get(inbox, headers=admin(a)).status_code == 403
            staff["status"] = "ACTIVE"
            queue = client.get(inbox, headers=admin(a)).json()["items"]
            assert len(queue) == 1 and queue[0]["id"] == item
            assert client.get(review + "/content", headers=admin(a)).status_code == 200
            assert client.put(review + "/" + decision, headers=admin(a)).status_code == 204
            assert client.put(review + "/REJECTED", headers=admin(a)).status_code == 409
            assert client.get(review + "/content", headers=admin(a)).status_code == 404
            assert client.get(submissions, headers=customer).json()["items"][0]["status"] == decision


def test_local_samples(media_app, monkeypatch):
    from media.api.samples import ADMIN, CUSTOMER, sample_router

    app, a, b, _, _ = media_app
    app.state.settings = replace(
        app.state.settings, sample_tenant=str(a), identity_url="http://identity", issuer="issuer"
    )
    app.include_router(sample_router())
    monkeypatch.setattr("media.core.customer.customer_subject", lambda *args: args[2])
    staff = {"id": str(uuid4()), "role": "TENANT_ADMIN", "status": "ACTIVE"}
    monkeypatch.setattr("media.core.customer.membership", lambda *args: {"membership": staff})

    def access(t, host="shop.localhost", requested=True, admin=False):
        channel = "tenant_admin" if admin else "storefront"
        audience = "identity-api" if admin else "identity-storefront-api"
        return headers(t) | {
            "X-Tenant-Context": token(t, hostname=host, channel=channel, prescription_requested=requested),
            "X-Identity-Context": token(t, hostname=host, channel=channel, aud=audience),
        }

    with TestClient(app) as client:
        for denied in (access(b), access(a, requested=False), access(a, host="shop.example.org")):
            assert client.get(CUSTOMER, headers=denied).status_code == 404
        user, reviewer = access(a), access(a, admin=True)
        path = CUSTOMER + "/sample"
        assert client.post(CUSTOMER, headers=user, content=b"file").status_code == 405
        assert client.post(path, headers=user, content=b"file").status_code == 415
        result = client.post(path, headers=user)
        assert result.status_code == 201
        assert client.post(path, headers=user).json() == result.json()
        assert client.get(ADMIN, headers=user).status_code == 403
        assert client.get(ADMIN, headers=access(b, admin=True)).status_code == 404
        other = user | {"Authorization": "Bearer other"}
        assert not client.get(CUSTOMER, headers=other).json()["items"]
        staff["role"] = "TENANT_OWNER"
        queue = client.get(ADMIN, headers=reviewer).json()
        assert queue["sample"] and len(queue["items"]) == 1
        decision = ADMIN + "/" + result.json()["id"] + "/APPROVED"
        assert client.put(decision, headers=reviewer).status_code == 204
        assert client.put(decision, headers=reviewer).status_code == 409
        assert client.get(CUSTOMER, headers=user).json()["items"][0]["status"] == "APPROVED"
