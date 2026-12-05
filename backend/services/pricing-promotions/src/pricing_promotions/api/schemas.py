from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_MONEY_MINOR = 9_000_000_000_000_000


class ScheduleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: UUID
    variant_id: UUID | None = None
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    mrp_minor: int = Field(ge=0, le=MAX_MONEY_MINOR)
    selling_price_minor: int = Field(ge=0, le=MAX_MONEY_MINOR)
    valid_from: datetime
    valid_until: datetime | None = None

    @model_validator(mode="after")
    def validate_schedule(self) -> ScheduleCreate:
        if self.selling_price_minor > self.mrp_minor:
            raise ValueError("selling_price_minor cannot exceed mrp_minor")
        if self.valid_from.tzinfo is None:
            raise ValueError("valid_from must include a timezone")
        if self.valid_until is not None:
            if self.valid_until.tzinfo is None:
                raise ValueError("valid_until must include a timezone")
            if self.valid_until <= self.valid_from:
                raise ValueError("valid_until must be later than valid_from")
        return self


class ScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    product_id: UUID
    variant_id: UUID | None
    currency: str
    mrp_minor: int
    selling_price_minor: int
    valid_from: datetime
    valid_until: datetime | None
    created_by_subject: str
    created_at: datetime
    price_kind: str = "LEGACY"
    offer_label: str | None = None
    stopped_at: datetime | None = None


class BasePriceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: UUID
    variant_id: UUID | None = None
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    mrp_minor: int = Field(ge=0, le=MAX_MONEY_MINOR)
    selling_price_minor: int = Field(ge=0, le=MAX_MONEY_MINOR)

    @model_validator(mode="after")
    def validate_amounts(self) -> BasePriceInput:
        if self.selling_price_minor > self.mrp_minor:
            raise ValueError("Selling price cannot exceed MRP")
        return self


class OfferInput(ScheduleCreate):
    offer_label: str | None = Field(default=None, min_length=1, max_length=60)

    @model_validator(mode="after")
    def require_end(self) -> OfferInput:
        if self.valid_until is None:
            raise ValueError("An offer must have an end date")
        if self.offer_label is not None:
            self.offer_label = self.offer_label.strip()
            if not self.offer_label or any(ord(char) < 32 for char in self.offer_label):
                raise ValueError("Offer label must contain printable text")
        return self


class PriceItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: UUID
    variant_id: UUID | None = None


class QuoteItemRequest(PriceItemRequest):
    quantity: int = Field(ge=1, le=1000)


class ResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    items: list[PriceItemRequest] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_items(self) -> ResolveRequest:
        keys = {(item.product_id, item.variant_id) for item in self.items}
        if len(keys) != len(self.items):
            raise ValueError("items must not contain duplicate product/variant pairs")
        return self


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    items: list[QuoteItemRequest] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_items(self) -> QuoteRequest:
        keys = {(item.product_id, item.variant_id) for item in self.items}
        if len(keys) != len(self.items):
            raise ValueError("items must not contain duplicate product/variant pairs")
        return self


class PriceSnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    product_id: UUID
    variant_id: UUID | None
    currency: str
    mrp_minor: int
    selling_price_minor: int
    savings_minor: int
    discount_percent: int
    price_schedule_id: UUID
    offer_label: str | None = None
    offer_ends_at: datetime | None = None


class QuoteLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    product_id: UUID
    variant_id: UUID | None
    quantity: int
    unit_mrp_minor: int
    unit_selling_price_minor: int
    line_mrp_minor: int
    line_discount_minor: int
    line_total_minor: int


class QuoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    currency: str
    subtotal_mrp_minor: int
    discount_minor: int
    total_minor: int
    expires_at: datetime
    created_at: datetime
    lines: tuple[QuoteLineResponse, ...]
