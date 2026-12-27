import hmac
from typing import Protocol
from uuid import UUID

from cart.domain import CartConflict, CartForbidden
from cart.repositories.postgres import CartRepository
from cart.api.schemas import Cart, CartLine, CompletePurchase, ValidatedProduct
from cart.core.security import new_guest_token, request_hash, token_hash


class CommerceGateway(Protocol):
    def validate(self, product_id: UUID, variant_id: UUID | None, currency: str) -> ValidatedProduct: ...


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

    def add(self, cart_id: UUID, product_id: UUID, variant_id: UUID | None, quantity: int, subject: str | None, guest_token: str | None, key: str, digest: str, *, saved: bool = False) -> Cart:
        with self.repository.mutation(cart_id) as repo:
            row = repo.cart(cart_id)
            self._authorize(row, subject, guest_token)
            if not repo.claim(cart_id, "ADD_LINE", key, digest):
                return self._view(row)
            current = repo.line_for_product(cart_id, product_id, variant_id)
            if saved and current:
                if not current.get("saved_for_later"):
                    raise CartConflict("Already in your cart. Use Save for later in the cart to move it.")
                return self._view(row)
            desired = quantity + (current["quantity"] if current and not current.get("saved_for_later") else 0)
            product = self.gateway.validate(product_id, variant_id, row["currency"])
            if not saved:
                self._check_quantity(desired, product)
            repo.upsert_line(cart_id, {**product.model_dump(), "saved_for_later": saved}, desired)
            return self._view(repo.cart(cart_id))

    def update(self, cart_id: UUID, line_id: UUID, quantity: int, subject: str | None, guest_token: str | None, key: str, digest: str) -> Cart:
        with self.repository.mutation(cart_id) as repo:
            row = repo.cart(cart_id)
            self._authorize(row, subject, guest_token)
            if not repo.claim(cart_id, "UPDATE_LINE", key, digest):
                return self._view(row)
            line = next((item for item in row["lines"] if item["id"] == line_id), None)
            if line is None:
                raise CartConflict("Cart line not found")
            if line.get("saved_for_later"):
                raise CartConflict("Move this item to your cart before changing its quantity")
            product = self.gateway.validate(line["product_id"], line["variant_id"], row["currency"])
            self._check_quantity(quantity, product)
            repo.update_quantity(cart_id, line_id, quantity, product.available_quantity, product.estimated_unit_price_cents)
            return self._view(repo.cart(cart_id))

    def set_saved(self, cart_id: UUID, line_id: UUID, saved: bool, subject: str | None, guest_token: str | None, key: str, digest: str) -> Cart:
        with self.repository.mutation(cart_id) as repo:
            row = repo.cart(cart_id)
            self._authorize(row, subject, guest_token)
            if not repo.claim(cart_id, "SAVE_LINE", key, digest):
                return self._view(row)
            line = next((item for item in row["lines"] if item["id"] == line_id), None)
            if line is None:
                raise CartConflict("Cart line not found")
            if bool(line.get("saved_for_later")) == saved:
                return self._view(row)
            if saved:
                repo.set_saved(cart_id, line_id, True)
            else:
                product = self.gateway.validate(line["product_id"], line["variant_id"], row["currency"])
                self._check_quantity(line["quantity"], product)
                repo.upsert_line(cart_id, product.model_dump(), line["quantity"])
            return self._view(repo.cart(cart_id))

    def remove(self, cart_id: UUID, line_id: UUID, subject: str | None, guest_token: str | None) -> Cart:
        with self.repository.mutation(cart_id) as repo:
            self._authorize(repo.cart(cart_id), subject, guest_token)
            repo.delete_line(cart_id, line_id)
            return self._view(repo.cart(cart_id))

    def clear(self, cart_id: UUID, subject: str | None, guest_token: str | None) -> Cart:
        with self.repository.mutation(cart_id) as repo:
            self._authorize(repo.cart(cart_id), subject, guest_token)
            repo.clear(cart_id)
            return self._view(repo.cart(cart_id))

    def complete_purchase(self, cart_id: UUID, purchase: CompletePurchase) -> None:
        purchased = {str(line.id): line.quantity for line in purchase.lines}
        if len(purchased) != len(purchase.lines):
            raise CartConflict("Purchased cart lines must be unique")
        with self.repository.mutation(cart_id) as repo:
            row = repo.cart(cart_id)
            self._authorize(row, purchase.customer_subject, None)
            if not repo.claim(cart_id, "COMPLETE_PURCHASE", str(purchase.order_id), request_hash(purchased)):
                return
            for line in row["lines"]:
                quantity = purchased.get(str(line["id"]))
                if quantity is None or line["saved_for_later"]:
                    continue
                remaining = line["quantity"] - quantity
                if remaining <= 0:
                    repo.delete_line(cart_id, line["id"])
                else:
                    repo.update_quantity(cart_id, line["id"], remaining, line["available_quantity"],
                                         line["estimated_unit_price_cents"])

    def merge(self, guest_cart_id: UUID, guest_token: str, subject: str | None) -> Cart:
        if not subject: raise CartForbidden("Customer authentication required")
        guest = self.repository.cart(guest_cart_id)
        if guest["status"] == "MERGED":
            return self._merged_cart(guest, guest_token, subject)
        self._authorize(guest, None, guest_token)
        customer_row = self.repository.create("CUSTOMER", None, subject)
        customer_id = customer_row["id"]
        with self.repository.mutation(guest_cart_id, customer_id) as repo:
            guest = repo.cart(guest_cart_id)
            if guest["status"] == "MERGED":
                return self._merged_cart(guest, guest_token, subject, repo)
            self._authorize(guest, None, guest_token)
            customer = repo.cart(customer_id)
            self._authorize(customer, subject, None)
            current = {(line["product_id"], line["variant_id"]): line for line in customer["lines"]}
            merged: list[dict] = []
            for line in guest["lines"]:
                existing = current.get((line["product_id"], line["variant_id"]))
                if line.get("saved_for_later"):
                    if not existing:
                        merged.append({**line, "name": line["product_name"]})
                    continue
                quantity = line["quantity"] + (existing["quantity"] if existing and not existing.get("saved_for_later") else 0)
                product = self.gateway.validate(line["product_id"], line["variant_id"], customer["currency"])
                self._check_quantity(quantity, product)
                merged.append({**product.model_dump(), "quantity": quantity})
            repo.merge(guest_cart_id, customer_id, merged)
            return self._view(repo.cart(customer_id))

    def _merged_cart(self, guest: dict, token: str, subject: str, repository=None) -> Cart:
        self._authorize({**guest, "status": "ACTIVE"}, None, token)
        customer = (repository or self.repository).cart(guest["merged_into_cart_id"])
        self._authorize(customer, subject, None)
        return self._view(customer)

    @staticmethod
    def _check_quantity(quantity: int, product: ValidatedProduct) -> None:
        if quantity > 1000:
            raise CartConflict("A cart line cannot contain more than 1000 units")
        if quantity > product.available_quantity:
            raise CartConflict(f"Only {product.available_quantity} units are currently available")

    @staticmethod
    def _authorize(row: dict, subject: str | None, guest_token: str | None) -> None:
        if row["status"] != "ACTIVE": raise CartConflict("Cart is not active")
        if row["owner_type"] == "CUSTOMER" and subject == row["customer_subject"]: return
        supplied = token_hash(guest_token) if guest_token else ""
        if row["owner_type"] == "GUEST" and supplied and hmac.compare_digest(supplied, row["guest_token_hash"]): return
        raise CartForbidden("Cart access denied")

    @staticmethod
    def _view(row: dict) -> Cart:
        active = []
        saved = []
        for item in row["lines"]:
            line = CartLine(id=item["id"], product_id=item["product_id"], variant_id=item["variant_id"], sku=item["sku"], name=item["product_name"], quantity=item["quantity"], estimated_unit_price_cents=item["estimated_unit_price_cents"], available_quantity=item["available_quantity"], estimated_line_total_cents=item["quantity"] * item["estimated_unit_price_cents"])
            (saved if item.get("saved_for_later") else active).append(line)
        return Cart(id=row["id"], status=row["status"], owner_type=row["owner_type"], currency=row["currency"], version=row["version"], lines=active, saved_lines=saved, estimated_subtotal_cents=sum(line.estimated_line_total_cents for line in active), updated_at=row["updated_at"])
