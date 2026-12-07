from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from orders.domain import OrderStatus

Amount = Annotated[int, Field(strict=True, ge=0, le=10**12)]


class PurchaseLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: UUID
    variant_id: UUID | None = None
    name: str = Field(min_length=1, max_length=255)
    sku: str = Field(min_length=1, max_length=100)
    quantity: int = Field(strict=True, ge=1, le=1000)
    unit_price_minor: Amount
    tax_minor: Amount


class Purchase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote_id: UUID
    customer_subject: str = Field(min_length=1, max_length=255)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    lines: list[PurchaseLine] = Field(min_length=1, max_length=100)
    delivery_minor: Amount
    delivery_address: dict[str, Annotated[str, Field(min_length=1, max_length=150)]] | None = Field(default=None, max_length=8)
    reservation_expires_at: datetime | None = None
    payment_method: Literal["COD"] | None = None

class Order(BaseModel):
    id: UUID
    status: OrderStatus
    snapshot: dict
    cash_collected_at: datetime | None = None


class FulfilmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["PACKED", "OUT_FOR_DELIVERY", "DELIVERED"]


class OrderPage(BaseModel):
    items: list[Order]
    next_cursor: UUID | None = None
