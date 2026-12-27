import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
from fastapi.testclient import TestClient

from inventory.main import app
from inventory.core.security import InventoryIdentity, require_inventory_staff
from inventory.repositories.postgres import InventoryRepository


def test_store_availability_is_tenant_scoped_and_cannot_grant_staff_access(tmp_path, monkeypatch):
    tenant_id, product_id, variant_id = uuid4(), uuid4(), uuid4()
    secret = "availability-context-test-signing-key"
    (tmp_path / "tenant.json").write_text(json.dumps({"runtime_password": "fixture"}))
    monkeypatch.setattr(app.state, "settings", replace(
        app.state.settings, tenant_context_signing_secret=secret, provisioned_secrets_dir=tmp_path,
    ))
    now = datetime.now(UTC)
    claims = {
        "iss": "platform-control-plane", "aud": "inventory-availability-api",
        "channel": "storefront", "exp": now + timedelta(minutes=1), "iat": now,
        "tenant_id": str(tenant_id), "hostname": "store.example.test",
        "database_name": "fixture_tenant", "schema_name": "invfx", "runtime_role": "inventory_rt",
        "secret_reference": "local-volume://tenant.json",
    }

    def available(repository, product, variant):
        assert repository.settings.database_url.endswith("/fixture_tenant")
        assert product == product_id and variant == variant_id
        return 4

    monkeypatch.setattr(InventoryRepository, "available_quantity", available)
    monkeypatch.setitem(app.dependency_overrides, require_inventory_staff,
                        lambda: InventoryIdentity("fixture", ("tenant-admin",)))
    headers = {"X-Tenant-Context": jwt.encode(claims, secret, algorithm="HS256")}
    url = f"/api/v1/store/availability/{product_id}?variant_id={variant_id}"
    with TestClient(app) as client:
        assert client.get(url).status_code == 404
        assert client.get(url, headers=headers).json() == {"available_quantity": 4}
        assert client.get("/api/v1/stock-items", headers=headers).status_code == 401
        monkeypatch.setattr(InventoryRepository, "available_quantities", lambda self, ids: {ids[0]: 4, ids[1]: 0})
        bulk = "/api/v1/store/availability"
        params = {"product_id": [str(product_id), str(variant_id)]}
        assert client.get(bulk, params=params, headers=headers).json() == {
            str(product_id): True, str(variant_id): False,
        }
        assert client.get(bulk, params={"product_id": [str(product_id)] * 101}, headers=headers).status_code == 422
        assert client.put("/api/v1/preferences", json={"batch_tracking_enabled": True}, headers=headers).status_code == 401
        claims["channel"] = "tenant_admin"
        headers["X-Tenant-Context"] = jwt.encode(claims, secret, algorithm="HS256")
        assert client.get(url, headers=headers).status_code == 403


def test_preferences_require_staff():
    with TestClient(app) as client:
        assert client.get("/api/v1/preferences").status_code == 401
        assert client.put("/api/v1/preferences", json={"batch_tracking_enabled": True}).status_code == 401


def test_health_is_public() -> None:
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "inventory"}


def test_inventory_requires_authentication() -> None:
    response = TestClient(app).get("/api/v1/stock-items")
    assert response.status_code in {401, 403}


def test_batch_endpoints_require_authentication() -> None:
    response = TestClient(app).get(
        "/api/v1/stock-items/00000000-0000-0000-0000-000000000001/batches"
    )
    assert response.status_code in {401, 403}


def test_dashboard_summary_requires_authentication() -> None:
    response = TestClient(app).get("/api/v1/dashboard/summary")
    assert response.status_code in {401, 403}


def test_inventory_alerts_require_authentication() -> None:
    response = TestClient(app).get("/api/v1/alerts?type=LOW_STOCK")
    assert response.status_code in {401, 403}
