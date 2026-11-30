import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from platform_control_plane.core.config import RuntimeSettings
from platform_control_plane.dependencies.database import get_session
from platform_control_plane.main import create_app


def test_local_preview_uses_verified_database_mapping(monkeypatch):
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("PLATFORM_CONTROL_RUNTIME_PASSWORD", "test")
    monkeypatch.setenv("APP_ENVIRONMENT", "local")

    class Result:
        def __init__(self, hostname):
            self.hostname = hostname

        def mappings(self):
            return self

        def one_or_none(self):
            if self.hostname != "localhost":
                return None
            return {
                "tenant_id": "00000000-0000-0000-0000-000000000001",
                "hostname": "localhost",
                "purpose": "STOREFRONT",
                "display_name": "Example Store",
                "tenant_status": "PENDING",
                "domain_status": "VERIFIED",
            }

    class Session:
        def execute(self, statement, parameters):
            return Result(parameters["hostname"])

    app = create_app()
    app.dependency_overrides[get_session] = lambda: Session()
    with TestClient(app, base_url="http://localhost") as client:
        preview = client.get("/_local/tenant").json()
        assert preview["display_name"] == "Example Store"
        assert preview["domain_status"] == "VERIFIED"
        assert preview["purpose"] == "STOREFRONT"
        assert (
            client.get("/_local/tenant", headers={"Host": "unknown.localhost"}).status_code == 404
        )
        assert client.get("/api/v1/tenants").status_code == 403


def test_local_preview_is_disabled_in_production(monkeypatch):
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("PLATFORM_CONTROL_RUNTIME_PASSWORD", "test")
    monkeypatch.setenv("APP_ENVIRONMENT", "production")
    monkeypatch.delenv("LOCAL_TENANT_LABELS", raising=False)
    with TestClient(create_app(), base_url="http://localhost") as client:
        assert client.get("/_local/tenant").status_code == 404


def test_local_tenant_admin_context_requires_active_verified_admin_domain(monkeypatch):
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("PLATFORM_CONTROL_RUNTIME_PASSWORD", "test")
    monkeypatch.setenv("APP_ENVIRONMENT", "local")

    class Result:
        def mappings(self):
            return self

        def one_or_none(self):
            return {
                "tenant_id": "00000000-0000-0000-0000-000000000001",
                "hostname": "admin.example.localhost",
                "purpose": "TENANT_ADMIN",
                "display_name": "Example Admin",
                "fallback_initials": "EA",
                "theme_key": "ocean_teal",
                "tenant_status": "ACTIVE",
                "domain_status": "VERIFIED",
            }

    class Session:
        def execute(self, statement, parameters):
            assert parameters["hostname"] == "admin.example.localhost"
            assert "d.purpose = 'TENANT_ADMIN'" in str(statement)
            assert "t.status = 'ACTIVE'" in str(statement)
            return Result()

    app = create_app()
    app.dependency_overrides[get_session] = lambda: Session()
    with TestClient(app, base_url="http://admin.example.localhost") as client:
        response = client.get("/_local/tenant-admin")
    assert response.status_code == 200
    assert response.json()["display_name"] == "Example Admin"
    assert response.json()["palette"]["primary"] == "#0969B8"


def test_public_storefront_context_returns_saved_branding_only_for_active_domain(monkeypatch):
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("PLATFORM_CONTROL_RUNTIME_PASSWORD", "test")

    class Result:
        def __init__(self, row):
            self.row = row

        def mappings(self):
            return self

        def one_or_none(self):
            return self.row

    class Session:
        def execute(self, statement, parameters):
            assert "d.purpose = 'STOREFRONT'" in str(statement)
            assert "t.status = 'ACTIVE'" in str(statement)
            if parameters["hostname"] != "shop.example.localhost":
                return Result(None)
            return Result(
                {
                    "hostname": "shop.example.localhost",
                    "display_name": "Example Health",
                    "fallback_initials": "EH",
                    "theme_key": "berry",
                    "logo_media_id": None,
                }
            )

    app = create_app()
    app.dependency_overrides[get_session] = lambda: Session()
    with TestClient(app, base_url="http://shop.example.localhost") as client:
        response = client.get("/_public/storefront-context")
        unknown = client.get(
            "/_public/storefront-context",
            headers={"Host": "unknown.localhost"},
        )
    assert response.status_code == 200
    assert response.json() == {
        "hostname": "shop.example.localhost",
        "display_name": "Example Health",
        "fallback_initials": "EH",
        "theme_key": "berry",
        "palette": {
            "name": "Berry",
            "primary": "#A33B71",
            "primary_dark": "#70264D",
            "accent": "#E57B59",
            "surface": "#FCF3F7",
        },
        "logo_media_id": None,
    }
    assert unknown.status_code == 404


def test_rejects_public_host_and_production_mapping():
    with pytest.raises(ValidationError):
        RuntimeSettings(
            db_host="localhost",
            platform_control_runtime_password="x",
            app_environment="local",
            local_tenant_labels='{"example.com":"Store"}',
        )
    with pytest.raises(ValidationError):
        RuntimeSettings(
            db_host="localhost",
            platform_control_runtime_password="x",
            app_environment="production",
            local_tenant_labels='{"localhost":"Store"}',
        )
