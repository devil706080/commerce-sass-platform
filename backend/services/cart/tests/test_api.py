from fastapi.testclient import TestClient

from cart.main import app


def test_health_is_public():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "cart"}


def test_cart_rejects_missing_tenant_context():
    response = TestClient(app).post("/api/v1/carts")
    assert response.status_code == 404


def test_browser_tenant_id_cannot_select_a_cart_database():
    response = TestClient(app).post("/api/v1/carts", headers={"X-Tenant-Id": "other-tenant"})
    assert response.status_code == 404
