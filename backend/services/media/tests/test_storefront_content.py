import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from media.api.routes import router
from media.core.security import Identity, require_media_identity
from media.config.settings import load_settings
from PIL import Image

SECRET = "test-only-media-context-secret-at-least-32-bytes"


@pytest.fixture
def media_app(tmp_path, monkeypatch):
    tenant_a, tenant_b, asset = uuid4(), uuid4(), uuid4()
    settings = replace(
        load_settings(),
        storage_root=tmp_path / "storage",
        provisioned_secrets_dir=tmp_path,
        tenant_context_signing_secret=SECRET,
    )
    for tenant in (tenant_a, tenant_b):
        (tmp_path / f"{tenant}.json").write_text(
            json.dumps({"runtime_password": "test-only"})
        )
    root = settings.storage_root / str(tenant_a)
    root.mkdir(parents=True)
    Image.new("RGB", (4, 4), color="white").save(root / f"{asset}.webp", "WEBP")
    rows = {(str(tenant_a), asset): (f"{asset}.webp", "image/webp", 1, 4, 4)}

    class ScopedRepository:
        def __init__(self, tenant_settings):
            self.tenant = tenant_settings.storage_root.name

        def get(self, asset_id):
            try:
                return rows[self.tenant, asset_id]
            except KeyError:
                raise LookupError("Media asset not found") from None

    monkeypatch.setattr("media.services.media.MediaRepository", ScopedRepository)
    app = FastAPI()
    app.state.settings = settings
    app.include_router(router)
    return app, tenant_a, tenant_b, asset, rows


def token(tenant, **changes):
    now = datetime.now(UTC)
    claims = {
        "iss": "platform-control-plane",
        "aud": "media-api",
        "iat": now,
        "exp": now + timedelta(minutes=1),
        "tenant_id": str(tenant),
        "hostname": "store.example.test",
        "channel": "storefront",
        "database_name": f"t_{tenant.hex}",
        "schema_name": "medfx",
        "runtime_role": f"t_{tenant.hex}_medfx_rt",
        "secret_reference": f"local-volume://{tenant}.json",
    }
    claims.update(changes)
    return jwt.encode(claims, SECRET, algorithm="HS256")


def test_storefront_read_returns_real_bytes_without_customer_login(media_app):
    app, tenant, _, asset, _ = media_app
    with TestClient(app) as client:
        response = client.get(
            f"/api/v1/store/media/{asset}/content",
            headers={"X-Tenant-Context": token(tenant)},
        )
    assert response.status_code == 200
    assert response.content[:4] == b"RIFF"
    assert response.headers["content-type"] == "image/webp"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-disposition"] == "inline"


def test_other_tenant_cannot_read_asset_or_choose_tenant_with_header(media_app):
    app, tenant_a, tenant_b, asset, _ = media_app
    with TestClient(app) as client:
        denied = client.get(
            f"/api/v1/store/media/{asset}/content",
            headers={
                "X-Tenant-Context": token(tenant_b),
                "X-Tenant-Id": str(tenant_a),
            },
        )
    assert denied.status_code == 404


@pytest.mark.parametrize(
    "changes,status",
    [
        ({"aud": "catalogue-api"}, 401),
        ({"exp": datetime.now(UTC) - timedelta(minutes=1)}, 401),
        ({"channel": "tenant_admin"}, 403),
        ({"channel": "unsupported"}, 401),
        ({"runtime_role": "unrelated_role"}, 401),
        ({"database_name": "another_database"}, 401),
        ({"schema_name": "orders"}, 401),
        ({"hostname": ""}, 401),
        ({"tenant_id": "../../private"}, 401),
        ({"secret_reference": "local-volume://../private.json"}, 401),
    ],
)
def test_storefront_rejects_invalid_or_wrong_channel_context(
    media_app, changes, status
):
    app, tenant, _, asset, _ = media_app
    with TestClient(app) as client:
        response = client.get(
            f"/api/v1/store/media/{asset}/content",
            headers={"X-Tenant-Context": token(tenant, **changes)},
        )
    assert response.status_code == status


def test_missing_and_forged_contexts_are_denied(media_app):
    app, _, _, asset, _ = media_app
    with TestClient(app) as client:
        assert client.get(f"/api/v1/store/media/{asset}/content").status_code == 404
        assert (
            client.get(
                f"/api/v1/store/media/{asset}/content",
                headers={"X-Tenant-Context": "forged"},
            ).status_code
            == 401
        )


def test_storefront_context_never_authorizes_admin_even_with_admin_identity(media_app):
    app, tenant, _, asset, _ = media_app
    app.dependency_overrides[require_media_identity] = lambda: Identity(
        "staff", ("tenant-admin",)
    )
    with TestClient(app) as client:
        headers = {"X-Tenant-Context": token(tenant)}
        assert (
            client.get(f"/api/v1/media/{asset}/content", headers=headers).status_code
            == 403
        )
        assert (
            client.delete(f"/api/v1/media/{asset}", headers=headers).status_code == 403
        )
        assert (
            client.post(
                "/api/v1/media",
                headers=headers,
                files={"file": ("test.png", b"invalid", "image/png")},
            ).status_code
            == 403
        )
        # Existing admin reads continue to work with the correct channel.
        assert (
            client.get(
                f"/api/v1/media/{asset}/content",
                headers={
                    "X-Tenant-Context": token(tenant, channel="tenant_admin"),
                },
            ).status_code
            == 200
        )


def test_reads_cannot_escape_tenant_directory_and_missing_files_return_404(media_app):
    app, tenant, _, asset, rows = media_app
    with TestClient(app) as client:
        headers = {"X-Tenant-Context": token(tenant)}
        rows[str(tenant), asset] = ("../../private.webp", "image/webp", 1, 1, 1)
        assert (
            client.get(
                f"/api/v1/store/media/{asset}/content", headers=headers
            ).status_code
            == 404
        )
        rows[str(tenant), asset] = ("missing.webp", "image/webp", 1, 1, 1)
        assert (
            client.get(
                f"/api/v1/store/media/{asset}/content", headers=headers
            ).status_code
            == 404
        )
        assert (
            client.delete(
                f"/api/v1/store/media/{asset}/content", headers=headers
            ).status_code
            == 405
        )
