from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import jwt
import pytest

from cart.services.commerce import HttpCommerceGateway
from cart.config.settings import Settings
from cart.domain import CartUnavailable


@pytest.mark.parametrize("foreign_tenant", [False, True])
def test_cart_gateway_uses_versioned_apis_and_checks_tenant(foreign_tenant):
    product, tenant = uuid4(), str(uuid4())
    settings = Settings(
        control_plane_url="http://control", catalogue_url="http://catalogue",
        inventory_url="http://inventory", pricing_url="http://pricing",
        tenant_context_signing_secret="cart-test-context-key-longer-than-32-bytes",
        broker_token="synthetic",
    )
    audience_by_service = {
        "catalogue_fixture": "catalogue-api",
        "pricing": "pricing-api",
        "inventory_fixture": "inventory-availability-api",
    }
    visited = []

    def handle(request):
        if request.url.host == "control":
            now = datetime.now(UTC)
            return httpx.Response(200, json={"token": jwt.encode({
                "tenant_id": str(uuid4()) if foreign_tenant else tenant,
                "hostname": "store.example.test", "channel": "storefront",
                "iss": "platform-control-plane", "iat": now, "exp": now + timedelta(minutes=1),
                "aud": audience_by_service[request.url.params["service_key"]],
            }, settings.tenant_context_signing_secret, algorithm="HS256")})
        visited.append(request.url.path)
        assert request.headers["X-Tenant-Context"]
        if request.url.host == "catalogue":
            return httpx.Response(200, json={
                "id": str(product), "name": "Example", "sku": "EXAMPLE", "published": True,
            })
        if request.url.host == "pricing":
            return httpx.Response(200, json=[{
                "product_id": str(product), "variant_id": None,
                "currency": "INR", "selling_price_minor": 199,
            }])
        return httpx.Response(200, json={"available_quantity": 3})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        gateway = HttpCommerceGateway(client, settings, "store.example.test", tenant)
        if foreign_tenant:
            with pytest.raises(CartUnavailable):
                gateway.validate(product, None, "INR")
            assert not visited
        else:
            result = gateway.validate(product, None, "INR")
            assert result.estimated_unit_price_cents == 199 and result.available_quantity == 3
            assert visited == [
                f"/api/v1/store/products/{product}",
                "/api/v1/prices/resolve",
                f"/api/v1/store/availability/{product}",
            ]
