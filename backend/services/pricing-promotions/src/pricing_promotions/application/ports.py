from datetime import datetime
from typing import Protocol
from uuid import UUID

from pricing_promotions.domain.models import (
    PriceKey,
    PriceQuote,
    PriceSchedule,
    RequestedItem,
    ScheduleCommand,
)


class PricingRepository(Protocol):
    def replace_offer(
        self,
        schedule_id: UUID,
        command: ScheduleCommand,
        *,
        idempotency_key: str,
        request_hash: str,
        subject: str,
    ) -> PriceSchedule: ...

    def stop_offer(
        self,
        schedule_id: UUID,
        *,
        idempotency_key: str,
        subject: str,
    ) -> PriceSchedule: ...

    def create_schedule(
        self,
        command: ScheduleCommand,
        *,
        idempotency_key: str,
        request_hash: str,
        subject: str,
    ) -> PriceSchedule: ...

    def list_schedules(
        self,
        *,
        product_id: UUID | None,
        limit: int,
        offset: int,
    ) -> tuple[PriceSchedule, ...]: ...

    def current_prices(
        self,
        items: tuple[RequestedItem, ...],
        *,
        currency: str,
        effective_at: datetime,
    ) -> dict[PriceKey, PriceSchedule]: ...

    def create_quote(
        self,
        quote: PriceQuote,
        *,
        idempotency_key: str,
        request_hash: str,
    ) -> PriceQuote: ...

    def quote_for_idempotency(
        self,
        *,
        idempotency_key: str,
        request_hash: str,
    ) -> PriceQuote | None: ...
