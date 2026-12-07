from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from checkout_orchestrator.domain import Stage


AddressText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]


class DeliveryAddress(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipient: AddressText
    phone: Annotated[str, StringConstraints(pattern=r"^\+?[0-9]{7,15}$")] | None = None
    address_line: AddressText
    city: AddressText
    region: AddressText
    postal_code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)]
    country_code: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]


class CheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cart_id: UUID
    address: DeliveryAddress


class ReviewLine(BaseModel):
    name: str
    quantity: int
    line_total_minor: int


class CheckoutResponse(BaseModel):
    id: UUID
    stage: Stage
    order_id: UUID | None = None
    payment_method: Literal["COD"] | None = None
    cod_confirmed: bool = False
    currency: str | None = None
    total_minor: int | None = None
    delivery_minor: int | None = None
    lines: tuple[ReviewLine, ...] = ()
