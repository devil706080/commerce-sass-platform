from uuid import uuid4

import pytest
from pydantic import ValidationError
from catalogue.api.schemas.category import CategoryCreate, CategoryUpdate
from fastapi import Request
from fastapi.testclient import TestClient

from catalogue.config.settings import load_settings
from catalogue.api.dependencies import storefront_context
from catalogue.repositories.extended_repository import ExtendedRepository
from catalogue.repositories.product_repository import ProductRepository
from catalogue.main import app


def allow_test_storefront_context(request: Request) -> None:
    request.state.tenant_settings = load_settings()


def storefront_client() -> TestClient:
    app.dependency_overrides[storefront_context] = allow_test_storefront_context
    return TestClient(app)


def test_admin_routes_require_authentication():
    with TestClient(app) as client:
        response = client.get("/api/v1/products")
    assert response.status_code in (401, 503)


def test_openapi_declares_bearer_authentication():
    with TestClient(app) as client:
        schema = client.get("/openapi.json").json()
    assert schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"


def test_public_catalogue_route_is_read_only(monkeypatch):
    monkeypatch.setattr(ProductRepository, "list", lambda *args, **kwargs: [])
    with storefront_client() as client:
        response = client.get("/api/v1/store/products")
    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json() == []


def test_public_categories_only_uses_catalogue_public_projection(monkeypatch):
    monkeypatch.setattr(ProductRepository, "public_categories", lambda *_: [])
    with storefront_client() as client:
        response = client.get("/api/v1/store/categories")
    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json() == []


def test_public_product_category_filter_is_forwarded(monkeypatch):
    received = {}

    def list_products(_self, search, published, limit, offset, category_slug=None):
        received.update(
            search=search,
            published=published,
            limit=limit,
            offset=offset,
            category_slug=category_slug,
        )
        return []

    monkeypatch.setattr(ProductRepository, "list", list_products)
    with storefront_client() as client:
        response = client.get("/api/v1/store/products?category=wellness")
    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert received == {
        "search": None,
        "published": True,
        "limit": 50,
        "offset": 0,
        "category_slug": "wellness",
    }


def test_public_product_images_use_published_projection(monkeypatch):
    received = {}

    def public_images(_self, product_id):
        received["product_id"] = str(product_id)
        return []

    monkeypatch.setattr(ExtendedRepository, "public_images", public_images)
    product_id = "11111111-1111-1111-1111-111111111111"
    with storefront_client() as client:
        response = client.get(f"/api/v1/store/products/{product_id}/images")
    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert received == {"product_id": product_id}


def test_public_catalogue_rejects_missing_tenant_context():
    app.dependency_overrides.clear()
    with TestClient(app) as client:
        response = client.get("/api/v1/store/products")
    assert response.status_code == 404


def test_category_icon_validation_and_reset():
    assert CategoryCreate(name="Care", slug="care", icon_key="aid").icon_key == "aid"
    assert CategoryUpdate(name="New").model_dump(exclude_unset=True) == {"name": "New"}
    assert CategoryUpdate(icon_key=None).model_dump(exclude_unset=True) == {"icon_key": None}
    with pytest.raises(ValidationError):
        CategoryUpdate(icon_key="../external")


def test_storefront_receives_selected_category_icon(monkeypatch):
    rows = [(uuid4(), "Care", "care", None, "aid")]
    monkeypatch.setattr(ProductRepository, "public_categories", lambda *_: rows)
    with storefront_client() as client:
        response = client.get("/api/v1/store/categories")
    app.dependency_overrides.clear()
    assert response.json()[0]["icon_key"] == "aid"
