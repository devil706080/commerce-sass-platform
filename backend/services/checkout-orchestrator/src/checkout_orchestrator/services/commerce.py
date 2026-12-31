from checkout_orchestrator.domain import Checkout, CheckoutConflict, OrderRejected
from checkout_orchestrator.services.inventory import InventoryGateway
from checkout_orchestrator.services.pricing import PriceGateway


class CommerceGateway(PriceGateway):
    def complete_cart(self, checkout: Checkout) -> None:
        lines = checkout.state["quote"].get("cart_lines", [])
        # Quotes persisted before Cart cleanup was introduced have no line IDs.
        if not lines or any("id" not in line for line in lines):
            return
        cart_id = checkout.request["cart_id"]
        base = str(self.config.cart_api_internal_url).rstrip("/")
        response = self.client.post(
            f"{base}/api/v1/carts/{cart_id}/complete-purchase",
            headers={"X-Tenant-Context": self.context("cart", "cart-api", "checkout")},
            json={
                "order_id": checkout.state["order_id"],
                "customer_subject": checkout.customer_subject,
                "lines": [{"id": line["id"], "quantity": line["quantity"]} for line in lines],
            },
        )
        response.raise_for_status()

    def reserve(self, checkout: Checkout) -> dict:
        if not self.config.orders_api_internal_url or self.config.checkout_tax_mode != "included":
            raise CheckoutConflict("Checkout confirmation is not configured")
        return InventoryGateway(self).reserve(checkout)

    def release(self, checkout: Checkout) -> None:
        InventoryGateway(self).release(checkout)

    def confirm_cod(self, checkout: Checkout) -> None:
        InventoryGateway(self).commit(checkout)
        base = str(self.config.orders_api_internal_url).rstrip("/")
        order_id = checkout.state["order_id"]
        response = self.client.post(f"{base}/api/v1/orders/{order_id}/confirm-cod", headers={
            "X-Tenant-Context": self.context("orders", "orders-api", "checkout"),
            "X-Orders-Checkout-Token": self.config.orders_checkout_token.get_secret_value(),
        })
        response.raise_for_status()

    def create_order(self, checkout: Checkout) -> str:
        quote = checkout.state["quote"]
        cart_lines = {(line["product_id"], line["variant_id"]): line for line in quote["cart_lines"]}
        lines = []
        for line in quote["lines"]:
            cart = cart_lines[(line["product_id"], line["variant_id"])]
            lines.append({
                "product_id": line["product_id"], "variant_id": line["variant_id"],
                "name": cart["name"], "sku": cart["sku"], "quantity": line["quantity"],
                "unit_price_minor": line["unit_selling_price_minor"], "tax_minor": 0,
            })
        base = str(self.config.orders_api_internal_url).rstrip("/")
        response = self.client.post(f"{base}/api/v1/orders", headers={
            "X-Tenant-Context": self.context("orders", "orders-api", "checkout"),
            "X-Orders-Checkout-Token": self.config.orders_checkout_token.get_secret_value(),
            "Idempotency-Key": str(checkout.id),
        }, json={
            "quote_id": quote["id"], "customer_subject": checkout.customer_subject,
            "currency": quote["currency"], "lines": lines,
            "delivery_minor": checkout.state["delivery_minor"],
            "delivery_address": checkout.request["address"],
            "reservation_expires_at": checkout.state["reservation_expires_at"],
            "payment_method": checkout.request.get("payment_method"),
        })
        if response.status_code == 409 and response.json().get("detail") == "Stock reservation expired":
            raise OrderRejected("Stock reservation expired")
        response.raise_for_status()
        return response.json()["id"]

    def customer_orders(self, subject, order_id, cursor, q, days, unshipped):
        params = {"order_id": order_id, "cursor": cursor, "q": q, "days": days, "unshipped": unshipped}
        return self._read_orders(subject, "", {k: str(v) for k, v in params.items() if v})

    def notification_products(self, subject, event_ids):
        return self._read_orders(subject, "/notification-products", {"event_id": list(map(str, event_ids))})

    def _read_orders(self, subject, path, params):
        base = str(self.config.orders_api_internal_url).rstrip("/")
        response = self.client.get(f"{base}/_internal/customer-orders{path}", headers={
            "X-Tenant-Context": self.context("orders", "orders-api", "checkout"),
            "X-Orders-Checkout-Token": self.config.orders_checkout_token.get_secret_value(),
            "X-Customer-Subject": subject,
        }, params=params)
        response.raise_for_status()
        return response.json()
