from uuid import UUID

import httpx
import jwt
from pydantic import BaseModel, Field, ValidationError

from cart.config.settings import Settings
from cart.domain import CartConflict, CartUnavailable
from cart.api.schemas import ValidatedProduct


class PublishedProduct(BaseModel):
    id: UUID
    name: str = Field(min_length=1, max_length=255)
    sku: str = Field(min_length=1, max_length=100)
    published: bool


class Price(BaseModel):
    product_id: UUID
    variant_id: UUID | None
    currency: str
    selling_price_minor: int = Field(ge=0, le=2_147_483_647)


class Availability(BaseModel):
    available_quantity: int = Field(ge=0)


class HttpCommerceGateway:
    def __init__(self, client: httpx.Client, settings: Settings, hostname: str, tenant_id: str):
        self.client = client
        self.settings = settings
        self.hostname = hostname
        self.tenant_id = tenant_id

    def _context(self, service: str, audience: str) -> str:
        settings = self.settings
        if not settings.control_plane_url or not settings.broker_token:
            raise CartUnavailable("Commerce routing is unavailable")
        response = self.client.post(
            f"{settings.control_plane_url}/_internal/tenant-context",
            params={"service_key": service, "channel": "storefront"},
            headers={"Authorization": f"Bearer {settings.broker_token}",
                     "X-Forwarded-Host": self.hostname},
        )
        response.raise_for_status()
        token = response.json()["token"]
        claims = jwt.decode(
            token, settings.tenant_context_signing_secret, algorithms=["HS256"],
            audience=audience, issuer="platform-control-plane",
            options={"require": ["exp", "iat", "tenant_id", "hostname", "channel"]},
        )
        if (claims["tenant_id"], claims["hostname"], claims["channel"]) != (
            self.tenant_id, self.hostname, "storefront",
        ):
            raise CartUnavailable("Commerce routing is unavailable")
        return token

    def _read(self, method: str, base: str, path: str, service: str, audience: str, **kwargs):
        if not base:
            raise CartUnavailable("Commerce validation is unavailable")
        return self.client.request(
            method, f"{base}{path}", headers={"X-Tenant-Context": self._context(service, audience)},
            **kwargs,
        )

    def validate(self, product_id: UUID, variant_id: UUID | None, currency: str) -> ValidatedProduct:
        if variant_id is not None:
            raise CartConflict("This storefront does not yet sell product variants")
        settings = self.settings
        try:
            product = self._read("GET", settings.catalogue_url, f"/api/v1/store/products/{product_id}",
                                 "catalogue_fixture", "catalogue-api")
            if product.status_code == 404:
                raise CartConflict("This product is no longer available")
            product.raise_for_status()
            item = PublishedProduct.model_validate(product.json())
            if item.id != product_id or not item.published:
                raise CartConflict("This product is no longer available")
            pricing = self._read(
                "POST", settings.pricing_url, "/api/v1/prices/resolve", "pricing", "pricing-api",
                json={"currency": currency, "items": [{"product_id": str(product_id)}]},
            )
            if pricing.status_code == 404:
                raise CartConflict("This product does not have a current price")
            pricing.raise_for_status()
            prices = pricing.json()
            if not isinstance(prices, list) or len(prices) != 1:
                raise CartUnavailable("Commerce validation is unavailable")
            price = Price.model_validate(prices[0])
            if (price.product_id, price.variant_id, price.currency) != (product_id, None, currency):
                raise CartUnavailable("Commerce validation is unavailable")
            stock = self._read(
                "GET", settings.inventory_url, f"/api/v1/store/availability/{product_id}",
                "inventory_fixture", "inventory-availability-api",
            )
            stock.raise_for_status()
            availability = Availability.model_validate(stock.json())
        except (httpx.HTTPError, jwt.PyJWTError, ValidationError, ValueError, KeyError, TypeError):
            raise CartUnavailable("Commerce validation is temporarily unavailable") from None
        return ValidatedProduct(
            product_id=item.id, variant_id=None, sku=item.sku, name=item.name,
            estimated_unit_price_cents=price.selling_price_minor,
            available_quantity=availability.available_quantity,
        )
