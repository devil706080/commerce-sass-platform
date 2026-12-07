from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from pricing_promotions.services.pricing import PricingService
from pricing_promotions.domain.models import (
    PriceKey,
    PriceQuote,
    PriceSchedule,
    RequestedItem,
    ScheduleCommand,
    discount_values,
)
from pricing_promotions.domain.errors import PriceNotFound, PricingConflict


class FakeRepository:
    def __init__(self, schedules: tuple[PriceSchedule, ...] = ()):
        self.schedules = schedules
        self.quotes: dict[str, tuple[str, PriceQuote]] = {}

    def create_schedule(self, command, *, idempotency_key, request_hash, subject):
        return PriceSchedule(
            id=uuid4(),
            created_at=datetime.now(UTC),
            created_by_subject=subject,
            **command.__dict__,
        )

    def list_schedules(self, *, product_id, limit, offset):
        schedules = self.schedules
        if product_id:
            schedules = tuple(item for item in schedules if item.product_id == product_id)
        return schedules[offset : offset + limit]

    def current_prices(self, items, *, currency, effective_at):
        requested = {PriceKey(item.product_id, item.variant_id) for item in items}
        return {
            PriceKey(schedule.product_id, schedule.variant_id): schedule
            for schedule in self.schedules
            if PriceKey(schedule.product_id, schedule.variant_id) in requested
            and schedule.currency == currency
            and schedule.valid_from <= effective_at
            and (schedule.valid_until is None or schedule.valid_until > effective_at)
        }

    def quote_for_idempotency(self, *, idempotency_key, request_hash):
        existing = self.quotes.get(idempotency_key)
        if existing is None:
            return None
        if existing[0] != request_hash:
            raise PricingConflict("Idempotency key was reused with different input")
        return existing[1]

    def create_quote(self, quote, *, idempotency_key, request_hash):
        existing = self.quote_for_idempotency(
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        if existing:
            return existing
        self.quotes[idempotency_key] = (request_hash, quote)
        return quote


def schedule(product_id: UUID, mrp: int = 10_000, selling: int = 8_000) -> PriceSchedule:
    now = datetime(2026, 11, 30, tzinfo=UTC)
    return PriceSchedule(
        id=uuid4(),
        product_id=product_id,
        variant_id=None,
        currency="INR",
        mrp_minor=mrp,
        selling_price_minor=selling,
        valid_from=now - timedelta(days=1),
        valid_until=None,
        created_by_subject="admin-subject",
        created_at=now - timedelta(days=1),
    )


def test_discount_is_derived_from_mrp_and_selling_price() -> None:
    assert discount_values(10_000, 8_000) == (2_000, 20)
    assert discount_values(100, 66) == (34, 34)
    assert discount_values(0, 0) == (0, 0)
    with pytest.raises(ValueError):
        discount_values(100, 101)


def test_quote_freezes_server_prices_and_totals() -> None:
    product_id = uuid4()
    repository = FakeRepository((schedule(product_id),))
    service = PricingService(repository, quote_ttl_seconds=300)
    now = datetime(2026, 11, 30, tzinfo=UTC)
    quote = service.quote(
        (RequestedItem(product_id, None, 3),),
        currency="INR",
        idempotency_key="quote-key-001",
        request_hash="same-request",
        now=now,
    )

    assert quote.subtotal_mrp_minor == 30_000
    assert quote.discount_minor == 6_000
    assert quote.total_minor == 24_000
    assert quote.lines[0].unit_selling_price_minor == 8_000
    assert quote.expires_at == now + timedelta(seconds=300)

    replay = service.quote(
        (RequestedItem(product_id, None, 3),),
        currency="INR",
        idempotency_key="quote-key-001",
        request_hash="same-request",
        now=now + timedelta(hours=1),
    )
    assert replay.id == quote.id


def test_quote_rejects_idempotency_reuse_and_missing_price() -> None:
    product_id = uuid4()
    repository = FakeRepository((schedule(product_id),))
    service = PricingService(repository, quote_ttl_seconds=300)
    service.quote(
        (RequestedItem(product_id, None, 1),),
        currency="INR",
        idempotency_key="quote-key-002",
        request_hash="request-one",
    )
    with pytest.raises(PricingConflict):
        service.quote(
            (RequestedItem(product_id, None, 1),),
            currency="INR",
            idempotency_key="quote-key-002",
            request_hash="request-two",
        )
    with pytest.raises(PriceNotFound):
        service.resolve((RequestedItem(uuid4(), None),), currency="INR")


def test_create_schedule_uses_admin_subject() -> None:
    repository = FakeRepository()
    service = PricingService(repository, quote_ttl_seconds=300)
    command = ScheduleCommand(
        product_id=uuid4(),
        variant_id=None,
        currency="INR",
        mrp_minor=50_000,
        selling_price_minor=45_000,
        valid_from=datetime.now(UTC),
        valid_until=None,
    )
    created = service.create_schedule(
        command,
        idempotency_key="price-key-001",
        request_hash="request-hash",
        subject="admin-subject",
    )
    assert created.created_by_subject == "admin-subject"
