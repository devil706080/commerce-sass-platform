from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from pricing_promotions.api.schemas import (
    BasePriceInput,
    OfferInput,
    QuoteRequest,
    ResolveRequest,
    ScheduleCreate,
)


def test_regular_price_and_offer_validation() -> None:
    values = {"product_id": uuid4(), "currency": "USD", "mrp_minor": 100, "selling_price_minor": 80}
    assert BasePriceInput(**values).currency == "USD"
    with pytest.raises(ValidationError):
        BasePriceInput(**{**values, "selling_price_minor": 101})
    now = datetime.now(UTC)
    with pytest.raises(ValidationError):
        OfferInput(**values, valid_from=now)
    with pytest.raises(ValidationError):
        OfferInput(**values, valid_from=now, valid_until=now + timedelta(hours=1), offer_label=" ")
    offer = OfferInput(
        **values, valid_from=now, valid_until=now + timedelta(hours=1), offer_label=" Winter offer "
    )
    assert offer.offer_label == "Winter offer"


def test_schedule_rejects_invalid_money_currency_and_window() -> None:
    now = datetime.now(UTC)
    with pytest.raises(ValidationError):
        ScheduleCreate(
            product_id=uuid4(),
            currency="inr",
            mrp_minor=100,
            selling_price_minor=80,
            valid_from=now,
        )
    with pytest.raises(ValidationError):
        ScheduleCreate(
            product_id=uuid4(),
            currency="INR",
            mrp_minor=100,
            selling_price_minor=101,
            valid_from=now,
        )
    with pytest.raises(ValidationError):
        ScheduleCreate(
            product_id=uuid4(),
            currency="INR",
            mrp_minor=100,
            selling_price_minor=80,
            valid_from=now,
            valid_until=now - timedelta(seconds=1),
        )


def test_price_requests_reject_duplicate_items() -> None:
    product_id = uuid4()
    duplicate = {
        "currency": "INR",
        "items": [
            {"product_id": product_id},
            {"product_id": product_id},
        ],
    }
    with pytest.raises(ValidationError):
        ResolveRequest.model_validate(duplicate)
    quote_duplicate = {
        "currency": "INR",
        "items": [
            {"product_id": product_id, "quantity": 1},
            {"product_id": product_id, "quantity": 2},
        ],
    }
    with pytest.raises(ValidationError):
        QuoteRequest.model_validate(quote_duplicate)
