from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class PriceKey:
    product_id: UUID
    variant_id: UUID | None


@dataclass(frozen=True)
class ScheduleCommand:
    product_id: UUID
    variant_id: UUID | None
    currency: str
    mrp_minor: int
    selling_price_minor: int
    valid_from: datetime
    valid_until: datetime | None
    price_kind: str = "LEGACY"
    offer_label: str | None = None


@dataclass(frozen=True)
class RequestedItem:
    product_id: UUID
    variant_id: UUID | None
    quantity: int = 1


@dataclass(frozen=True)
class PriceSchedule:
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


@dataclass(frozen=True)
class PriceSnapshot:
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


@dataclass(frozen=True)
class QuoteLine:
    product_id: UUID
    variant_id: UUID | None
    quantity: int
    unit_mrp_minor: int
    unit_selling_price_minor: int
    line_mrp_minor: int
    line_discount_minor: int
    line_total_minor: int


@dataclass(frozen=True)
class PriceQuote:
    id: UUID
    currency: str
    subtotal_mrp_minor: int
    discount_minor: int
    total_minor: int
    expires_at: datetime
    created_at: datetime
    lines: tuple[QuoteLine, ...]


def discount_values(mrp_minor: int, selling_price_minor: int) -> tuple[int, int]:
    if mrp_minor < 0 or selling_price_minor < 0 or selling_price_minor > mrp_minor:
        raise ValueError("selling price must be between zero and MRP")
    savings = mrp_minor - selling_price_minor
    percentage = 0 if mrp_minor == 0 else (savings * 100 + mrp_minor // 2) // mrp_minor
    return savings, percentage
