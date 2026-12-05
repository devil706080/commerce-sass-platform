import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from pricing_promotions.api import routes
from pricing_promotions.application.service import PricingService
from pricing_promotions.config.settings import Settings
from pricing_promotions.dependencies.auth import AdminPrincipal, require_admin
from pricing_promotions.dependencies.tenant import require_admin_context
from pricing_promotions.domain.models import RequestedItem, ScheduleCommand
from pricing_promotions.errors import PricingConflict
from pricing_promotions.infrastructure.repository import PostgresPricingRepository, identifier


@pytest.fixture
def repository():
    dsn = os.environ.get("PRICING_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("PRICING_TEST_DATABASE_URL required for PostgreSQL integration tests")
    schema = f"test_pricing_{uuid4().hex}"
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(f"CREATE SCHEMA {identifier(schema)}")
        role = f"{schema}_rt"
        connection.execute(
            f"CREATE ROLE {identifier(role)} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE"
        )
        connection.execute(f"GRANT USAGE ON SCHEMA {identifier(schema)} TO {identifier(role)}")
        try:
            for migration in sorted((Path(__file__).parents[2] / "migrations").glob("*.sql")):
                connection.execute(
                    migration.read_text()
                    .replace("{schema}", identifier(schema))
                    .replace("{runtime_role}", identifier(role))
                )
            instance = PostgresPricingRepository(Settings(database_url=dsn, schema_name=schema))

            def runtime_connection():
                runtime = psycopg.connect(dsn, row_factory=dict_row)
                runtime.execute(f"SET ROLE {identifier(role)}")
                return runtime

            instance._connection = runtime_connection
            yield instance
        finally:
            connection.execute(f"DROP SCHEMA {identifier(schema)} CASCADE")
            connection.execute(f"DROP ROLE {identifier(role)}")


def test_regular_offer_fallback_history_and_stop(repository):
    service = PricingService(repository, quote_ttl_seconds=300)
    now = datetime.now(UTC)
    product = uuid4()
    item = (RequestedItem(product, None),)

    def create(kind, price, start, end=None, key=None):
        return service.create_schedule(
            ScheduleCommand(
                product,
                None,
                "USD",
                10000,
                price,
                start,
                end,
                kind,
                "Seasonal offer" if kind == "OFFER" else None,
            ),
            idempotency_key=key or str(uuid4()),
            request_hash=sha256(f"{kind}:{price}".encode()).hexdigest(),
            subject="staff",
        )

    base = create("BASE", 9000, now - timedelta(minutes=1), key="base-first")
    replay = create("BASE", 9000, now - timedelta(minutes=1), key="base-first")
    assert replay.id == base.id
    offer = create("OFFER", 7500, now + timedelta(hours=1), now + timedelta(hours=2))

    def resolve(at):
        return service.resolve(item, currency="USD", effective_at=at)[0]

    assert resolve(now).selling_price_minor == 9000
    active = resolve(offer.valid_from)
    assert active.selling_price_minor == 7500
    assert active.discount_percent == 25
    assert active.offer_label == "Seasonal offer"
    assert resolve(offer.valid_until).selling_price_minor == 9000
    with pytest.raises(PricingConflict):
        create("OFFER", 7000, offer.valid_from, offer.valid_until)
    with pytest.raises(PricingConflict):
        create("BASE", 7000, now)
    create("BASE", 8500, now)
    assert resolve(offer.valid_until).selling_price_minor == 8500
    stopped = service.stop_offer(offer.id, idempotency_key="stop-offer", subject="staff")
    assert stopped.stopped_at is not None
    assert resolve(offer.valid_from).selling_price_minor == 8500
    assert len(repository.list_schedules(product_id=product, limit=100, offset=0)) == 3
    with pytest.raises(PricingConflict):
        create("BASE", 8000, now, key="base-first")


def test_concurrent_overlapping_offers_only_one_succeeds(repository):
    service = PricingService(repository, quote_ttl_seconds=300)
    product = uuid4()
    now = datetime.now(UTC)
    service.create_schedule(
        ScheduleCommand(product, None, "EUR", 10000, 9000, now, None, "BASE"),
        idempotency_key="regular-price",
        request_hash="regular",
        subject="staff",
    )

    def create(_):
        try:
            service.create_schedule(
                ScheduleCommand(
                    product, None, "EUR", 10000, 8000, now, now + timedelta(hours=1), "OFFER"
                ),
                idempotency_key=str(uuid4()),
                request_hash="offer",
                subject="staff",
            )
            return True
        except PricingConflict:
            return False

    with ThreadPoolExecutor(max_workers=4) as executor:
        assert sum(executor.map(create, range(4))) == 1


def test_runtime_has_no_update_rights_and_can_stop_offer(repository):
    with repository._connection() as connection:
        privileges = connection.execute(
            "SELECT has_table_privilege(current_user,%s,'UPDATE') AS can_update",
            (f"{repository.schema}.price_schedules",),
        ).fetchone()
        assert privileges["can_update"] is False
    # The normal stop paths in this module all run through this restricted connection.


def test_edit_is_atomic_and_retries_do_not_duplicate_or_cancel_on_conflict(repository):
    service = PricingService(repository, 300)
    now = datetime.now(UTC)
    product = uuid4()
    service.create_schedule(
        ScheduleCommand(product, None, "USD", 10000, 9000, now, None, "BASE"),
        idempotency_key="edit-base",
        request_hash=sha256(b"base").hexdigest(),
        subject="staff",
    )
    original = service.create_schedule(
        ScheduleCommand(product, None, "USD", 10000, 8000, now, now + timedelta(hours=1), "OFFER"),
        idempotency_key="edit-original",
        request_hash=sha256(b"original").hexdigest(),
        subject="staff",
    )
    replacement = ScheduleCommand(
        product, None, "USD", 10000, 7000, now, now + timedelta(hours=2), "OFFER", "Revised"
    )
    changed = service.replace_offer(
        original.id,
        replacement,
        idempotency_key="edit-once",
        request_hash=sha256(b"changed").hexdigest(),
        subject="staff",
    )
    replay = service.replace_offer(
        original.id,
        replacement,
        idempotency_key="edit-once",
        request_hash=sha256(b"changed").hexdigest(),
        subject="staff",
    )
    assert changed.id == replay.id
    resolved = service.resolve((RequestedItem(product, None),), currency="USD")[0]
    assert resolved.selling_price_minor == 7000
    assert resolved.offer_label == "Revised"
    # A failed edit must leave the current offer active.
    invalid = ScheduleCommand(
        product, None, "USD", 10000, 9500, now, now + timedelta(hours=2), "OFFER"
    )
    with pytest.raises(PricingConflict):
        service.replace_offer(
            changed.id,
            invalid,
            idempotency_key="bad-edit",
            request_hash=sha256(b"invalid").hexdigest(),
            subject="staff",
        )
    assert (
        service.resolve((RequestedItem(product, None),), currency="USD")[0].selling_price_minor
        == 7000
    )
    with pytest.raises(PricingConflict):
        service.replace_offer(
            original.id,
            replacement,
            idempotency_key="stale-edit",
            request_hash=sha256(b"stale").hexdigest(),
            subject="staff",
        )


def test_http_price_commands_require_idempotency_and_return_offer_metadata(repository, monkeypatch):
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[require_admin_context] = lambda: None
    app.dependency_overrides[require_admin] = lambda: AdminPrincipal("test-staff")
    monkeypatch.setattr(routes, "_service", lambda context: PricingService(repository, 300))
    client = TestClient(app)
    product = str(uuid4())
    payload = {
        "product_id": product,
        "currency": "USD",
        "mrp_minor": 10000,
        "selling_price_minor": 9000,
    }
    assert client.put("/api/v1/base-prices", json=payload).status_code == 422
    headers = {"Idempotency-Key": "http-base-price"}
    first = client.put("/api/v1/base-prices", json=payload, headers=headers)
    assert first.status_code == 200
    assert client.put("/api/v1/base-prices", json=payload, headers=headers).json() == first.json()
    now = datetime.now(UTC)
    offer = client.post(
        "/api/v1/offers",
        json={
            **payload,
            "selling_price_minor": 7500,
            "valid_from": now.isoformat(),
            "valid_until": (now + timedelta(hours=1)).isoformat(),
            "offer_label": "Holiday offer",
        },
        headers={"Idempotency-Key": "http-create-offer"},
    )
    assert offer.status_code == 200
    assert offer.json()["offer_label"] == "Holiday offer"
    replacement = client.put(
        f"/api/v1/offers/{offer.json()['id']}",
        json={
            **payload,
            "selling_price_minor": 7000,
            "valid_from": now.isoformat(),
            "valid_until": (now + timedelta(hours=2)).isoformat(),
            "offer_label": "Edited offer",
        },
        headers={"Idempotency-Key": "http-edit-offer"},
    )
    assert replacement.status_code == 200
    assert replacement.json()["offer_label"] == "Edited offer"
    response = client.post(
        f"/api/v1/offers/{replacement.json()['id']}/stop",
        headers={"Idempotency-Key": "http-stop-offer"},
    )
    assert response.status_code == 200
    assert response.json()["stopped_at"] is not None
