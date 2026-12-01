from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pricing_promotions.application.ports import PricingRepository
from pricing_promotions.domain.models import (
    PriceKey,
    PriceQuote,
    PriceSchedule,
    PriceSnapshot,
    QuoteLine,
    RequestedItem,
    ScheduleCommand,
    discount_values,
)
from pricing_promotions.errors import PriceNotFound


class PricingService:
    def __init__(self, repository: PricingRepository, quote_ttl_seconds: int):
        self.repository = repository
        self.quote_ttl_seconds = quote_ttl_seconds

    def create_schedule(
        self,
        command: ScheduleCommand,
        *,
        idempotency_key: str,
        request_hash: str,
        subject: str,
    ) -> PriceSchedule:
        discount_values(command.mrp_minor, command.selling_price_minor)
        return self.repository.create_schedule(
            command,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            subject=subject,
        )

    def list_schedules(
        self,
        *,
        product_id: UUID | None,
        limit: int,
        offset: int,
    ) -> tuple[PriceSchedule, ...]:
        return self.repository.list_schedules(
            product_id=product_id,
            limit=limit,
            offset=offset,
        )

    def resolve(
        self,
        items: tuple[RequestedItem, ...],
        *,
        currency: str,
        effective_at: datetime | None = None,
    ) -> tuple[PriceSnapshot, ...]:
        at = effective_at or datetime.now(UTC)
        schedules = self.repository.current_prices(items, currency=currency, effective_at=at)
        snapshots: list[PriceSnapshot] = []
        for item in items:
            key = PriceKey(item.product_id, item.variant_id)
            schedule = schedules.get(key)
            if schedule is None:
                raise PriceNotFound("Current price is unavailable for one or more items")
            savings, percentage = discount_values(
                schedule.mrp_minor,
                schedule.selling_price_minor,
            )
            snapshots.append(
                PriceSnapshot(
                    product_id=item.product_id,
                    variant_id=item.variant_id,
                    currency=schedule.currency,
                    mrp_minor=schedule.mrp_minor,
                    selling_price_minor=schedule.selling_price_minor,
                    savings_minor=savings,
                    discount_percent=percentage,
                    price_schedule_id=schedule.id,
                )
            )
        return tuple(snapshots)

    def quote(
        self,
        items: tuple[RequestedItem, ...],
        *,
        currency: str,
        idempotency_key: str,
        request_hash: str,
        now: datetime | None = None,
    ) -> PriceQuote:
        existing = self.repository.quote_for_idempotency(
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        if existing is not None:
            return existing
        created_at = now or datetime.now(UTC)
        snapshots = self.resolve(items, currency=currency, effective_at=created_at)
        lines = tuple(
            QuoteLine(
                product_id=item.product_id,
                variant_id=item.variant_id,
                quantity=item.quantity,
                unit_mrp_minor=snapshot.mrp_minor,
                unit_selling_price_minor=snapshot.selling_price_minor,
                line_mrp_minor=snapshot.mrp_minor * item.quantity,
                line_discount_minor=snapshot.savings_minor * item.quantity,
                line_total_minor=snapshot.selling_price_minor * item.quantity,
            )
            for item, snapshot in zip(items, snapshots, strict=True)
        )
        subtotal = sum(line.line_mrp_minor for line in lines)
        discount = sum(line.line_discount_minor for line in lines)
        quote = PriceQuote(
            id=uuid4(),
            currency=currency,
            subtotal_mrp_minor=subtotal,
            discount_minor=discount,
            total_minor=subtotal - discount,
            expires_at=created_at + timedelta(seconds=self.quote_ttl_seconds),
            created_at=created_at,
            lines=lines,
        )
        return self.repository.create_quote(
            quote,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
