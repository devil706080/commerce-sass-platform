from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


FREE_DELIVERY_MINOR = 0


class Stage(StrEnum):
    STARTED = "STARTED"
    QUOTED = "QUOTED"
    RESERVED = "RESERVED"
    RELEASING = "RELEASING"
    ORDER_CREATED = "ORDER_CREATED"
    FAILED = "FAILED"


class CheckoutConflict(Exception):
    pass


class OrderRejected(Exception):
    """The Orders contract guarantees that the request did not create an order."""


@dataclass(frozen=True)
class Checkout:
    id: UUID
    customer_subject: str
    request: dict
    stage: Stage
    state: dict
