import hmac
from typing import Protocol
from uuid import UUID

from cart.errors import CartConflict, CartForbidden, CartUnavailable
from cart.repository import CartRepository
from cart.schemas import Cart, CartLine, ValidatedProduct
from cart.security import new_guest_token, token_hash


class CommerceGateway(Protocol):
    def validate(self, product_id: UUID, variant_id: UUID | None) -> ValidatedProduct: ...


class UnconfiguredCommerceGateway:
    def validate(self, product_id: UUID, variant_id: UUID | None) -> ValidatedProduct:
        raise CartUnavailable("Catalogue and Inventory service contracts are not configured")


class CartService:
    def __init__(self, repository: CartRepository, gateway: CommerceGateway):
        self.repository = repository
        self.gateway = gateway

    def create(self, subject: str | None) -> tuple[Cart, str | None]:
        token = None if subject else new_guest_token()
        row = self.repository.create("CUSTOMER" if subject else "GUEST", token_hash(token) if token else None, subject)
        return self._view(self.repository.cart(row["id"])), token

    def get(self, cart_id: UUID, subject: str | None, guest_token: str | None) -> Cart:
        row = self.repository.cart(cart_id); self._authorize(row, subject, guest_token)
        return self._view(row)

    def add(self, cart_id: UUID, product_id: UUID, variant_id: UUID | None, quantity: int, subject: str | None, guest_token: str | None, key: str, digest: str) -> Cart:
        row = self.repository.cart(cart_id); self._authorize(row, subject, guest_token)
        current = self.repository.line_for_product(cart_id, product_id, variant_id)
        desired = quantity + (current["quantity"] if current else 0)
        product = self.gateway.validate(product_id, variant_id)
        if desired > product.available_quantity: raise CartConflict(f"Only {product.available_quantity} units are currently available")
        if not self.repository.claim(cart_id, "ADD_LINE", key, digest): return self._view(self.repository.cart(cart_id))
        self.repository.upsert_line(cart_id, product.model_dump(), desired)
        return self._view(self.repository.cart(cart_id))

    def update(self, cart_id: UUID, line_id: UUID, quantity: int, subject: str | None, guest_token: str | None, key: str, digest: str) -> Cart:
        row = self.repository.cart(cart_id); self._authorize(row, subject, guest_token)
        line = next((item for item in row["lines"] if item["id"] == line_id), None)
        if line is None: raise CartConflict("Cart line not found")
        product = self.gateway.validate(line["product_id"], line["variant_id"])
        if quantity > product.available_quantity: raise CartConflict(f"Only {product.available_quantity} units are currently available")
        if not self.repository.claim(cart_id, "UPDATE_LINE", key, digest): return self._view(self.repository.cart(cart_id))
        self.repository.update_quantity(cart_id, line_id, quantity, product.available_quantity, product.estimated_unit_price_cents)
        return self._view(self.repository.cart(cart_id))

    def remove(self, cart_id: UUID, line_id: UUID, subject: str | None, guest_token: str | None) -> Cart:
        row = self.repository.cart(cart_id); self._authorize(row, subject, guest_token)
        self.repository.delete_line(cart_id, line_id); return self._view(self.repository.cart(cart_id))

    def clear(self, cart_id: UUID, subject: str | None, guest_token: str | None) -> Cart:
        row = self.repository.cart(cart_id); self._authorize(row, subject, guest_token)
        self.repository.clear(cart_id); return self._view(self.repository.cart(cart_id))

    def merge(self, guest_cart_id: UUID, guest_token: str, subject: str | None) -> Cart:
        if not subject: raise CartForbidden("Customer authentication required")
        guest = self.repository.cart(guest_cart_id)
        self._authorize(guest, None, guest_token)
        customer_row = self.repository.create("CUSTOMER", None, subject)
        customer = self.repository.cart(customer_row["id"])
        current = {(line["product_id"], line["variant_id"]): line for line in customer["lines"]}
        merged: list[dict] = []
        for line in guest["lines"]:
            existing = current.get((line["product_id"], line["variant_id"]))
            quantity = line["quantity"] + (existing["quantity"] if existing else 0)
            product = self.gateway.validate(line["product_id"], line["variant_id"])
            if quantity > product.available_quantity: raise CartConflict(f"Only {product.available_quantity} units of {product.name} are currently available")
            merged.append({**product.model_dump(), "quantity": quantity})
        self.repository.merge(guest_cart_id, customer["id"], merged)
        return self._view(self.repository.cart(customer["id"]))

    @staticmethod
    def _authorize(row: dict, subject: str | None, guest_token: str | None) -> None:
        if row["status"] != "ACTIVE": raise CartConflict("Cart is not active")
        if row["owner_type"] == "CUSTOMER" and subject == row["customer_subject"]: return
        supplied = token_hash(guest_token) if guest_token else ""
        if row["owner_type"] == "GUEST" and supplied and hmac.compare_digest(supplied, row["guest_token_hash"]): return
        raise CartForbidden("Cart access denied")

    @staticmethod
    def _view(row: dict) -> Cart:
        lines = [CartLine(id=item["id"], product_id=item["product_id"], variant_id=item["variant_id"], sku=item["sku"], name=item["product_name"], quantity=item["quantity"], estimated_unit_price_cents=item["estimated_unit_price_cents"], available_quantity=item["available_quantity"], estimated_line_total_cents=item["quantity"] * item["estimated_unit_price_cents"]) for item in row["lines"]]
        return Cart(id=row["id"], status=row["status"], owner_type=row["owner_type"], currency=row["currency"], version=row["version"], lines=lines, estimated_subtotal_cents=sum(line.estimated_line_total_cents for line in lines), updated_at=row["updated_at"])
