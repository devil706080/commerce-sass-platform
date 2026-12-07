from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from cart.domain import CartConflict, CartForbidden
from cart.api.schemas import CompletePurchase, ValidatedProduct
from cart.core.security import token_hash
from cart.services.cart import CartService


class Gateway:
    available = 5
    def validate(self, product_id, variant_id, currency):
        return ValidatedProduct(product_id=product_id, variant_id=variant_id, sku="SKU-1", name="Product", estimated_unit_price_cents=1250, available_quantity=self.available)


class Repository:
    def __init__(self): self.carts = {}; self.keys = set()
    @contextmanager
    def mutation(self, *cart_ids):
        yield self
    def create(self, owner_type, guest_hash, subject):
        row = {"id": uuid4(), "status": "ACTIVE", "owner_type": owner_type, "guest_token_hash": guest_hash, "customer_subject": subject, "currency": "INR", "version": 0, "updated_at": datetime.now(UTC), "lines": []}; self.carts[row["id"]] = row; return row
    def cart(self, cart_id): return self.carts[cart_id]
    def claim(self, cart_id, operation, key, digest):
        marker = (cart_id, operation, key)
        if marker in self.keys: return False
        self.keys.add(marker); return True
    def line_for_product(self, cart_id, product_id, variant_id): return next((x for x in self.carts[cart_id]["lines"] if x["product_id"] == product_id and x["variant_id"] == variant_id), None)
    def upsert_line(self, cart_id, product, quantity):
        line = self.line_for_product(cart_id, product["product_id"], product["variant_id"])
        if line: line.update(quantity=quantity, estimated_unit_price_cents=product["estimated_unit_price_cents"], available_quantity=product["available_quantity"])
        else: self.carts[cart_id]["lines"].append({"id": uuid4(), **product, "product_name": product["name"], "quantity": quantity})
        self.carts[cart_id]["version"] += 1
    def merge(self, guest_cart_id, customer_cart_id, products):
        for product in products: self.upsert_line(customer_cart_id, product, product["quantity"])
        self.carts[guest_cart_id]["status"] = "MERGED"


def test_guest_cart_requires_its_secret_and_add_is_idempotent():
    repo, gateway = Repository(), Gateway(); service = CartService(repo, gateway)
    cart, secret = service.create(None)
    with pytest.raises(CartForbidden): service.get(cart.id, None, "wrong")
    product_id = uuid4()
    first = service.add(cart.id, product_id, None, 2, None, secret, "request-0001", "a" * 64)
    replay = service.add(cart.id, product_id, None, 2, None, secret, "request-0001", "a" * 64)
    assert first.lines[0].quantity == replay.lines[0].quantity == 2
    assert first.estimated_subtotal_cents == 2500


def test_customer_subject_cannot_read_another_customers_cart():
    repo = Repository(); service = CartService(repo, Gateway()); cart, _ = service.create("customer-a")
    with pytest.raises(CartForbidden): service.get(cart.id, "customer-b", None)


def test_checkout_removes_only_purchased_quantities_once():
    from unittest.mock import Mock

    repo = Repository()
    repo.update_quantity = Mock()
    repo.delete_line = Mock()
    service = CartService(repo, Gateway())
    cart, _ = service.create("customer-a")
    bought, saved, added = uuid4(), uuid4(), uuid4()
    repo.cart(cart.id)["lines"] = [
        dict(id=bought, quantity=5, saved_for_later=False, available_quantity=8, estimated_unit_price_cents=1250),
        dict(id=saved, quantity=2, saved_for_later=True),
        dict(id=added, quantity=1, saved_for_later=False),
    ]
    purchase = CompletePurchase(order_id=uuid4(), customer_subject="customer-a",
                                lines=[dict(id=bought, quantity=2), dict(id=saved, quantity=2)])
    service.complete_purchase(cart.id, purchase)
    service.complete_purchase(cart.id, purchase)
    repo.update_quantity.assert_called_once_with(cart.id, bought, 3, 8, 1250)
    repo.delete_line.assert_not_called()
    with pytest.raises(CartForbidden):
        service.complete_purchase(cart.id, purchase.model_copy(update={"customer_subject": "customer-b"}))


def test_stock_limit_is_enforced():
    repo, gateway = Repository(), Gateway(); service = CartService(repo, gateway); cart, secret = service.create(None)
    with pytest.raises(CartConflict): service.add(cart.id, uuid4(), None, 6, None, secret, "request-0002", "b" * 64)


def test_guest_cart_merges_into_authenticated_customer_cart():
    repo, gateway = Repository(), Gateway(); service = CartService(repo, gateway)
    guest, secret = service.create(None); product_id = uuid4()
    service.add(guest.id, product_id, None, 2, None, secret, "request-0003", "c" * 64)
    merged = service.merge(guest.id, secret, "customer-a")
    assert merged.owner_type == "CUSTOMER" and merged.lines[0].quantity == 2
    assert repo.carts[guest.id]["status"] == "MERGED"
