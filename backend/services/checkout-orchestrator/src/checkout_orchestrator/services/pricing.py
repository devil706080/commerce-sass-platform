from checkout_orchestrator.core.security import verify_tenant
from checkout_orchestrator.domain import CheckoutConflict


class PriceGateway:
    def __init__(self, client, config, tenant, customer_token):
        self.client = client
        self.config = config
        self.tenant = tenant
        self.customer_token = customer_token

    def context(self, service: str, audience: str, channel: str = "storefront") -> str:
        credential = (self.config.orders_checkout_token if channel == "checkout"
                      else self.config.tenant_context_broker_token)
        if credential is None:
            raise CheckoutConflict("Checkout service credential unavailable")
        response = self.client.post(
            f"{str(self.config.control_plane_internal_url).rstrip('/')}/_internal/tenant-context",
            params={"service_key": service, "channel": channel},
            headers={
                "Authorization": "Bearer " + credential.get_secret_value(),
                "X-Forwarded-Host": self.tenant.hostname,
            },
        )
        response.raise_for_status()
        token = response.json()["token"]
        claims = verify_tenant(token, self.config, audience, channel)
        if claims["tenant_id"] != str(self.tenant.id) or claims["hostname"] != self.tenant.hostname:
            raise CheckoutConflict("Commerce context differs from checkout")
        return token

    def quote(self, checkout):
        cart = self.client.get(
            f"{str(self.config.cart_api_internal_url).rstrip('/')}/api/v1/carts/{checkout.request['cart_id']}",
            headers={"X-Tenant-Context": self.context("cart", "cart-api"),
                     "Authorization": "Bearer " + self.customer_token},
        )
        if cart.status_code in (403, 404):
            raise CheckoutConflict("Customer cart unavailable")
        cart.raise_for_status()
        cart_data = cart.json()
        if cart_data["status"] != "ACTIVE" or cart_data["owner_type"] != "CUSTOMER" or not cart_data["lines"]:
            raise CheckoutConflict("An active customer cart with items is required")
        items = [{field: line[field] for field in ("product_id", "variant_id", "quantity")}
                 for line in cart_data["lines"]]
        if len(items) > 100:
            raise CheckoutConflict("Checkout supports up to 100 cart lines")
        response = self.client.post(
            f"{str(self.config.pricing_api_internal_url).rstrip('/')}/api/v1/quotes",
            headers={"X-Tenant-Context": self.context("pricing", "pricing-api"),
                     "Idempotency-Key": str(checkout.id)},
            json={"currency": cart_data["currency"], "items": items},
        )
        if response.status_code in (404, 409):
            raise CheckoutConflict("Cart prices changed or are unavailable")
        response.raise_for_status()
        quote = response.json()
        return {**quote, "cart_lines": [
            {field: line[field] for field in ("id", "product_id", "variant_id", "quantity", "sku", "name")}
            for line in cart_data["lines"]
        ]}
