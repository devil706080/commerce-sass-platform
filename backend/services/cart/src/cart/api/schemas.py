from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class CartLineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    saved_for_later: StrictBool = False
    product_id: UUID
    variant_id: UUID | None = None
    quantity: int = Field(ge=1, le=1000)


class SavedLineUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    saved_for_later: StrictBool


class CartLineUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: int = Field(ge=1, le=1000)


class ValidatedProduct(BaseModel):
    product_id: UUID
    variant_id: UUID | None = None
    sku: str
    name: str
    estimated_unit_price_cents: int = Field(ge=0)
    available_quantity: int = Field(ge=0)


class CartLine(ValidatedProduct):
    id: UUID
    quantity: int
    estimated_line_total_cents: int


class Cart(BaseModel):
    id: UUID
    status: Literal["ACTIVE", "MERGED", "CONVERTED", "ABANDONED"]
    owner_type: Literal["GUEST", "CUSTOMER"]
    currency: str
    version: int
    saved_lines: list[CartLine] = Field(default_factory=list)
    lines: list[CartLine] = Field(default_factory=list)
    estimated_subtotal_cents: int
    pricing_status: Literal["ESTIMATED"] = "ESTIMATED"
    updated_at: datetime


class CartCreated(BaseModel):
    cart: Cart
    guest_token: str | None = None


class MergeRequest(BaseModel):
    guest_cart_id: UUID
    guest_token: str = Field(min_length=32, max_length=256)


class PurchasedLine(BaseModel):
    id: UUID
    quantity: int = Field(ge=1, le=1000)


class CompletePurchase(BaseModel):
    order_id: UUID
    customer_subject: str = Field(min_length=1, max_length=255)
    lines: list[PurchasedLine] = Field(min_length=1, max_length=100)


