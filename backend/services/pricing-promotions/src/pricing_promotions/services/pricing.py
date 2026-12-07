from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pricing_promotions.services.ports import PricingRepository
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
from pricing_promotions.domain.errors import PriceNotFound, PricingConflict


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
        if command.price_kind == "BASE" and command.valid_until is not None:
            raise PricingConflict("Regular prices cannot expire")
        if command.price_kind == "OFFER":
            if command.valid_until is None:
                raise PricingConflict("An offer must have an end date")
            if command.valid_until <= command.valid_from:
                raise PricingConflict("Offer end must follow its start")
        return self.repository.create_schedule(
            command,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            subject=subject,
        )

    def stop_offer(
        self,
        schedule_id: UUID,
        *,
        idempotency_key: str,
        subject: str,
    ) -> PriceSchedule:
        return self.repository.stop_offer(
            schedule_id, idempotency_key=idempotency_key, subject=subject
        )

    def replace_offer(
        self,
        schedule_id: UUID,
        command: ScheduleCommand,
        *,
        idempotency_key: str,
        request_hash: str,
        subject: str,
    ) -> PriceSchedule:
        discount_values(command.mrp_minor, command.selling_price_minor)
        if command.price_kind != "OFFER" or command.valid_until is None:
            raise PricingConflict("An edited offer requires a bounded offer period")
        if command.valid_until <= command.valid_from:
            raise PricingConflict("Offer end must follow its start")
        return self.repository.replace_offer(
            schedule_id,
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
                    offer_label=schedule.offer_label if schedule.price_kind == "OFFER" else None,
                    offer_ends_at=schedule.valid_until if schedule.price_kind == "OFFER" else None,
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
