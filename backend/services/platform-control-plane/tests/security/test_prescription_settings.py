from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from platform_control_plane.api.routes.prescriptions import router
from platform_control_plane.api.schemas.prescriptions import PrescriptionSettings


@pytest.mark.parametrize("method", ["GET", "PUT"])
def test_requires_operator(method):
    app = FastAPI()
    app.include_router(router)
    app.state.settings = SimpleNamespace(oidc_issuer="issuer", oidc_audience="api", oidc_jwks_url="keys")
    response = TestClient(app).request(method, f"/api/v1/tenants/{uuid4()}/prescriptions")
    assert response.status_code == 401


@pytest.mark.parametrize("active", [True, False])
@pytest.mark.parametrize("requested", [True, False])
@pytest.mark.parametrize("cleared", [True, False])
def test_all_conditions_required(active, requested, cleared):
    settings = PrescriptionSettings(
        tenant_id=uuid4(), active=active, requested=requested, cleared=cleared, revision=0
    )
    assert settings.enabled is (active and requested and cleared)
