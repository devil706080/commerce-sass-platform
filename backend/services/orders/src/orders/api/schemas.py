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

class CustomerRequest(BaseModel):
    rating: int | None = Field(default=None, strict=True, ge=1, le=5)
    sku: str = Field(min_length=1, max_length=100)
    kind: Literal["return", "replacement", "product_review", "seller_feedback", "delivery_feedback"]
    message: str = Field(min_length=1, max_length=1000)


class RefundUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    stage: Literal["APPROVED", "REJECTED", "PROCESSING", "COMPLETED"]
    reason: str | None = Field(default=None, min_length=1, max_length=400)
    reference: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_./-]{2,79}$")


class RefundEvent(BaseModel):
    stage: str
    recorded_at: datetime


class RefundView(BaseModel):
    amount_minor: int
    stage: str
    reason: str | None = None
    reference: str | None = None
    history: list[RefundEvent]


class RequestView(CustomerRequest):
    refund: RefundView | None = None
    replacement_id: UUID | None = None
    stage: str | None = None
    disposition: str | None = None
    reason: str | None = None
    updated_at: datetime | None = None


class ReturnUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sku: str = Field(min_length=1, max_length=100)
    stage: Literal["APPROVED", "REJECTED", "PICKED_UP", "RECEIVED", "INSPECTED", "COMPLETED", "REFUND_REQUESTED"]
    disposition: Literal["HOLD", "RESTOCK"] | None = None
    reason: str | None = Field(default=None, min_length=1, max_length=400)


class Cancellation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Literal["Ordered by mistake", "Change delivery address", "No longer needed",
                    "Delivery delay", "Stock unavailable", "Customer requested", "Other"]


class CancellationDetails(BaseModel):
    cancellation_reason: str | None = None
    cancellation_actor: str | None = None
    cancelled_at: datetime | None = None


class DeliveryPolicy(BaseModel):
    max_attempts: int = Field(strict=True, ge=1, le=10)


class DeliveryAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["FAIL", "RETRY", "RETURN", "RECEIVE", "INSPECT", "COMPLETE"]
    attempt: int = Field(strict=True, ge=1, le=10)
    reason: Literal["Customer refused", "Customer unavailable", "Incorrect address",
                    "Unable to contact customer", "Payment unavailable", "Package damaged", "Other"] | None = None
    sku: str | None = Field(default=None, min_length=1, max_length=100)
    disposition: Literal["HOLD", "RESTOCK"] | None = None


class DeliveryEvent(BaseModel):
    action: str
    attempt: int
    reason: str | None
    recorded_at: datetime


class StaffDeliveryEvent(DeliveryEvent):
    sku: str
    disposition: str | None


class Order(CancellationDetails):
    delivery_attempt: int = 1
    delivery_history: list[StaffDeliveryEvent] = Field(default_factory=list)
    created_at: datetime | None = None
    id: UUID
    requests: list[RequestView] = Field(default_factory=list)
    status: OrderStatus
    snapshot: dict
    cash_collected_at: datetime | None = None


class FulfilmentUpdate(BaseModel):
    attempt: int = Field(default=1, strict=True, ge=1, le=10)
    model_config = ConfigDict(extra="forbid")
    status: Literal["PACKED", "OUT_FOR_DELIVERY", "DELIVERED"]


class OrderPage(DeliveryPolicy):
    items: list[Order]
    next_cursor: UUID | None = None


class CustomerSnapshot(BaseModel):
    replacement_for: UUID | None = None
    subtotal_minor: int
    delivery_minor: int
    tax_minor: int
    delivery_address: dict[str, str] | None = None
    payment_method: str | None = None
    currency: str
    total_minor: int
    lines: list[PurchaseLine]


class CustomerOrder(CancellationDetails):
    delivery_history: list[DeliveryEvent] = Field(default_factory=list)
    return_deadlines: dict[str,datetime] | None = None
    id: UUID
    created_at: datetime
    requests: list[RequestView] = Field(default_factory=list)
    status: OrderStatus
    snapshot: CustomerSnapshot


class CustomerOrders(BaseModel):
    items: list[CustomerOrder]
    next_cursor: UUID | None




class ReturnPolicy(BaseModel):
    return_days: int = Field(strict=True, ge=0, le=365)
