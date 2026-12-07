from collections import Counter
from datetime import datetime, timezone

from checkout_orchestrator.domain import Checkout, CheckoutConflict
from checkout_orchestrator.services.pricing import PriceGateway


class InventoryGateway:
    def __init__(self, gateway: PriceGateway):
        self.gateway = gateway

    def request(self, suffix: str, payload: dict | None = None) -> dict:
        base = self.gateway.config.inventory_api_internal_url
        if base is None:
            raise CheckoutConflict("Inventory integration unavailable")
        response = self.gateway.client.post(
            f"{str(base).rstrip('/')}/api/v1/checkout/reservations{suffix}",
            headers={"X-Tenant-Context": self.gateway.context(
                "inventory_fixture", "inventory-reservations-api", "checkout",
            )},
            json=payload,
        )
        if response.status_code == 409:
            raise CheckoutConflict("Inventory could not reserve or release the requested stock")
        response.raise_for_status()
        return response.json()

    def reserve(self, checkout: Checkout) -> dict:
        quote = checkout.state["quote"]
        if datetime.fromisoformat(quote["expires_at"]) <= datetime.now(timezone.utc):
            raise CheckoutConflict("Checkout quote expired")
        quantities = Counter()
        for line in quote["cart_lines"]:
            quantities[line["sku"]] += line["quantity"]
        reference = f"checkout:{checkout.id}"
        reservation = self.request("", {
            "idempotency_key": reference, "source_reference": reference,
            "lines": [{"sku": sku, "quantity": quantity} for sku, quantity in sorted(quantities.items())],
        })
        if reservation["status"] != "ACTIVE":
            raise CheckoutConflict("Checkout reservation expired or is unavailable")
        return {"reservation_id": reservation["id"], "reservation_expires_at": reservation["expires_at"]}

    def release(self, checkout: Checkout) -> None:
        self.request(f"/{checkout.state['reservation_id']}/release")

    def commit(self, checkout: Checkout) -> None:
        reservation = self.request(f"/{checkout.state['reservation_id']}/commit")
        if reservation["status"] != "COMMITTED":
            raise CheckoutConflict("Stock commitment could not be verified")
