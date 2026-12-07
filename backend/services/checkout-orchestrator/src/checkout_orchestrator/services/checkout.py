from typing import Protocol
from uuid import UUID

from checkout_orchestrator.domain import FREE_DELIVERY_MINOR, Checkout, CheckoutConflict, OrderRejected, Stage


class CheckoutStore(Protocol):
    def begin(self, key: UUID, customer_subject: str, request: dict) -> Checkout: ...
    def get(self, key: UUID, customer_subject: str) -> Checkout: ...
    def advance(self, checkout: Checkout, stage: Stage, state: dict) -> Checkout: ...


class Commerce(Protocol):
    def quote(self, checkout: Checkout) -> dict: ...
    def reserve(self, checkout: Checkout) -> dict: ...
    def create_order(self, checkout: Checkout) -> str: ...
    def complete_cart(self, checkout: Checkout) -> None: ...
    def confirm_cod(self, checkout: Checkout) -> None: ...
    def release(self, checkout: Checkout) -> None: ...


class CheckoutService:
    def __init__(self, store: CheckoutStore, commerce: Commerce):
        self.store = store
        self.commerce = commerce

    def prepare(self, key: UUID, customer_subject: str, request: dict) -> Checkout:
        checkout = self.store.begin(key, customer_subject, request)
        if checkout.stage == Stage.STARTED:
            quote = self.commerce.quote(checkout)
            checkout = self.store.advance(checkout, Stage.QUOTED, {
                "quote": quote, "delivery_minor": FREE_DELIVERY_MINOR,
            })
        return checkout

    def submit(self, key: UUID, customer_subject: str, request: dict) -> Checkout:
        return self.confirm(self.prepare(key, customer_subject, request).id, customer_subject)

    def confirm(self, key: UUID, customer_subject: str) -> Checkout:
        checkout = self.store.get(key, customer_subject)
        if checkout.stage == Stage.STARTED:
            raise CheckoutConflict("Prepare a checkout quote before confirming")
        while True:
            match checkout.stage:
                case Stage.QUOTED:
                    reservation = self.commerce.reserve(checkout)
                    checkout = self.store.advance(
                        checkout, Stage.RESERVED, {**checkout.state, **reservation},
                    )
                case Stage.RESERVED:
                    try:
                        order = self.commerce.create_order(checkout)
                    except OrderRejected:
                        checkout = self.store.advance(checkout, Stage.RELEASING, checkout.state)
                    else:
                        checkout = self.store.advance(
                            checkout, Stage.ORDER_CREATED, {**checkout.state, "order_id": order},
                        )
                case Stage.RELEASING:
                    self.commerce.release(checkout)
                    checkout = self.store.advance(checkout, Stage.FAILED, checkout.state)
                case Stage.ORDER_CREATED:
                    if checkout.request.get("payment_method") == "COD" and not checkout.state.get("cod_confirmed"):
                        self.commerce.confirm_cod(checkout)
                        checkout = self.store.advance(checkout, Stage.ORDER_CREATED,
                                                      {**checkout.state, "cod_confirmed": True})
                    if not checkout.state.get("cart_completed"):
                        self.commerce.complete_cart(checkout)
                        checkout = self.store.advance(checkout, Stage.ORDER_CREATED,
                                                      {**checkout.state, "cart_completed": True})
                    return checkout
                case Stage.FAILED:
                    return checkout
