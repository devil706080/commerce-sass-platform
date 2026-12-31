from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    event_id: UUID
    event_type: Literal[
        "order.confirmed.v1",
        "order.cancelled.v1",
        "order.replacement.v1",
        "order.packed.v1",
        "order.out_for_delivery.v1",
        "order.delivered.v1",
        "order.delivery_failed.v1",
        "order.rto_in_transit.v1",
        "order.rto_received.v1",
        "order.rto_completed.v1",
        "return.requested.v1",
        "return.approved.v1",
        "return.rejected.v1",
        "return.picked_up.v1",
        "return.received.v1",
        "return.completed.v1",
        "replacement.requested.v1",
        "replacement.approved.v1",
        "replacement.rejected.v1",
        "replacement.picked_up.v1",
        "replacement.received.v1",
        "replacement.waiting_stock.v1",
        "replacement.refund_requested.v1",
        "refund.requested.v1",
        "refund.approved.v1",
        "refund.rejected.v1",
        "refund.processing.v1",
        "refund.completed.v1",
    ]
    occurred_at: AwareDatetime
    tenant_id: UUID
    aggregate_id: UUID
    correlation_id: UUID
    causation_id: UUID
    audience: Literal["customer", "staff"]
    recipient_id: UUID


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tenant_id: UUID
    hostname: str = Field(min_length=1, max_length=253, pattern=r"^[a-z0-9.-]+$")
    lease: UUID
