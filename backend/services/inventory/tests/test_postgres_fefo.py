import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, timedelta
from uuid import uuid4

import psycopg
import pytest

from inventory.config.settings import Settings
from inventory.domain import InventoryConflict
from inventory.repositories.postgres import InventoryRepository
from inventory.api.schemas import (
    BatchCreate,
    ReservationCreate,
    StockItemCreate,
    StockReceiptCreate,
    WarehouseCreate,
)


pytestmark = pytest.mark.integration


@dataclass
class InventoryTestContext:
    repository: InventoryRepository
    warehouse_ids: list = field(default_factory=list)
    stock_item_ids: list = field(default_factory=list)
    batch_ids: list = field(default_factory=list)
    reservation_ids: list = field(default_factory=list)


@pytest.fixture()
def repository():
    migrator_url = os.getenv("INVENTORY_TEST_MIGRATOR_DATABASE_URL")
    runtime_url = os.getenv("INVENTORY_TEST_RUNTIME_DATABASE_URL")
    runtime_role = os.getenv("INVENTORY_TEST_RUNTIME_ROLE")
    if not migrator_url or not runtime_url or not runtime_role:
        pytest.skip("Inventory PostgreSQL test credentials are not configured")

    schema_name = os.getenv("INVENTORY_TEST_SCHEMA", "invfx")
    assert schema_name.replace("_", "").isalnum()
    context = InventoryTestContext(
        InventoryRepository(Settings(database_url=runtime_url, schema_name=schema_name))
    )
    original = context.repository.preferences()["batch_tracking_enabled"]
    try:
        yield context
    finally:
        context.repository.set_batch_tracking(original)
        with psycopg.connect(migrator_url, autocommit=True) as connection:
            if context.reservation_ids:
                connection.execute(
                    f"DELETE FROM {schema_name}.refund_conversions WHERE reservation_id=ANY(%s)",
                    (context.reservation_ids,),
                )
                connection.execute(
                    f"DELETE FROM {schema_name}.reservation_allocations WHERE reservation_id=ANY(%s)",
                    (context.reservation_ids,),
                )
                connection.execute(
                    f"DELETE FROM {schema_name}.reservation_lines WHERE reservation_id=ANY(%s)",
                    (context.reservation_ids,),
                )
                connection.execute(
                    f"DELETE FROM {schema_name}.reservations WHERE id=ANY(%s)",
                    (context.reservation_ids,),
                )
            if context.batch_ids:
                connection.execute(
                    f"DELETE FROM {schema_name}.batch_events WHERE batch_id=ANY(%s)",
                    (context.batch_ids,),
                )
            if context.stock_item_ids:
                connection.execute(
                    f"DELETE FROM {schema_name}.stock_movements WHERE stock_item_id=ANY(%s)",
                    (context.stock_item_ids,),
                )
            if context.batch_ids:
                connection.execute(
                    f"DELETE FROM {schema_name}.batches WHERE id=ANY(%s)",
                    (context.batch_ids,),
                )
            if context.stock_item_ids:
                connection.execute(
                    f"DELETE FROM {schema_name}.stock_items WHERE id=ANY(%s)",
                    (context.stock_item_ids,),
                )
            if context.warehouse_ids:
                connection.execute(
                    f"DELETE FROM {schema_name}.warehouses WHERE id=ANY(%s)",
                    (context.warehouse_ids,),
                )


def _stock(
    context: InventoryTestContext, sku: str, tracking_mode: str = "BATCH_EXPIRY"
):
    if tracking_mode == "BATCH_EXPIRY":
        context.repository.set_batch_tracking(True)
    warehouse = context.repository.create_warehouse(
        WarehouseCreate(code=f"W-{uuid4().hex[:8].upper()}", name="Integration warehouse")
    )
    context.warehouse_ids.append(warehouse["id"])
    item = context.repository.create_stock_item(
        StockItemCreate(
            product_id=uuid4(),
            sku=sku,
            warehouse_id=warehouse["id"],
            low_stock_threshold=1,
            tracking_mode=tracking_mode,
        )
    )
    context.stock_item_ids.append(item["id"])
    return item


def test_reservation_allocates_earliest_expiry_first(
    repository: InventoryTestContext,
) -> None:
    item = _stock(repository, f"FEFO-{uuid4().hex[:8]}")
    later = repository.repository.create_batch(
        item["id"],
        BatchCreate(
            lot_number="LATER",
            quantity=5,
            expires_on=date.today() + timedelta(days=90),
            idempotency_key=f"receipt-{uuid4()}",
        ),
        "integration-test",
    )
    repository.batch_ids.append(later["id"])
    earlier = repository.repository.create_batch(
        item["id"],
        BatchCreate(
            lot_number="EARLIER",
            quantity=5,
            expires_on=date.today() + timedelta(days=30),
            idempotency_key=f"receipt-{uuid4()}",
        ),
        "integration-test",
    )
    repository.batch_ids.append(earlier["id"])
    reservation = repository.repository.reserve(
        ReservationCreate(
            idempotency_key=f"reserve-{uuid4()}",
            source_reference=f"order-{uuid4()}",
            lines=[{"sku": item["sku"], "quantity": 7}],
        ),
        "integration-test",
    )
    repository.reservation_ids.append(reservation["id"])

    assert [(row["batch_id"], row["quantity"]) for row in reservation["allocations"]] == [
        (earlier["id"], 5),
        (later["id"], 2),
    ]


def test_concurrent_reservations_do_not_oversell(repository: InventoryTestContext) -> None:
    item = _stock(repository, f"RACE-{uuid4().hex[:8]}")
    batch = repository.repository.create_batch(
        item["id"],
        BatchCreate(
            lot_number="ONLY-ONE",
            quantity=1,
            expires_on=date.today() + timedelta(days=30),
            idempotency_key=f"receipt-{uuid4()}",
        ),
        "integration-test",
    )
    repository.batch_ids.append(batch["id"])

    def reserve_once():
        try:
            reservation = repository.repository.reserve(
                ReservationCreate(
                    idempotency_key=f"reserve-{uuid4()}",
                    source_reference=f"order-{uuid4()}",
                    lines=[{"sku": item["sku"], "quantity": 1}],
                ),
                "integration-test",
            )
            repository.reservation_ids.append(reservation["id"])
            return "reserved"
        except InventoryConflict:
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = sorted(executor.map(lambda _: reserve_once(), range(2)))
    assert results == ["rejected", "reserved"]


@pytest.mark.parametrize(
    "environment_name",
    ["INVENTORY_TEST_CROSS_TENANT_URL_A", "INVENTORY_TEST_CROSS_TENANT_URL_B"],
)
def test_cross_tenant_database_access_is_denied(environment_name: str) -> None:
    database_url = os.getenv(environment_name)
    if not database_url:
        pytest.skip("Cross-tenant Inventory database credentials are not configured")
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(database_url, connect_timeout=3)


def test_default_location_and_simple_receipt_are_idempotent(
    repository: InventoryTestContext,
) -> None:
    assert any(warehouse["code"] == "MAIN" for warehouse in repository.repository.list_warehouses())
    item = _stock(repository, f"SIMPLE-{uuid4().hex[:8]}", tracking_mode="SIMPLE")
    key = f"receipt-{uuid4()}"
    payload = StockReceiptCreate(quantity=4, source_reference="TEST-GRN", idempotency_key=key)
    first = repository.repository.receive_simple_stock(item["id"], payload, "integration-test")
    second = repository.repository.receive_simple_stock(item["id"], payload, "integration-test")
    assert first["id"] == second["id"]
    current = repository.repository.list_stock(item["sku"])[0]
    assert current["available"] == 4
    assert current["tracking_mode"] == "SIMPLE"
    summary = repository.repository.dashboard_summary()
    assert summary["tracked_products"] >= 1
    assert summary["available_units"] >= 4


def test_batch_preference_keeps_existing_stock(repository):
    repo = repository.repository
    existing = _stock(repository, f"TRACK-{uuid4().hex[:8]}")
    repo.set_batch_tracking(False)
    assert not repo.preferences()["batch_tracking_enabled"]
    assert repo.list_stock(existing["sku"])[0]["tracking_mode"] == "BATCH_EXPIRY"
    with pytest.raises(InventoryConflict, match="Enable batch tracking"):
        repo.create_stock_item(StockItemCreate(
            product_id=uuid4(), warehouse_id=existing["warehouse_id"],
            sku=f"BLOCK-{uuid4().hex[:8]}", tracking_mode="BATCH_EXPIRY",
        ))
    simple = _stock(repository, f"PLAIN-{uuid4().hex[:8]}", tracking_mode="SIMPLE")
    assert repo.available_quantities([simple["product_id"], existing["product_id"]]) == {
        simple["product_id"]: 0, existing["product_id"]: 0,
    }


@pytest.mark.parametrize("commit", [False, True])
def test_checkout_cancellation_restores_exact_batch_once(repository, commit):
    repo = repository.repository
    item = _stock(repository, f"CANCEL-{uuid4().hex[:8]}")
    batch = repo.create_batch(item["id"], BatchCreate(
        lot_number="TEST", quantity=7, expires_on=date.today() + timedelta(days=30),
        idempotency_key=f"receipt-{uuid4()}"), "test")
    repository.batch_ids.append(batch["id"])
    key = uuid4()
    ref = f"checkout:{key}"
    reservation = repo.reserve(ReservationCreate(
        idempotency_key=ref, source_reference=ref, lines=[{"sku": item["sku"], "quantity": 3}]
    ), "checkout")
    repository.reservation_ids.append(reservation["id"])
    if commit:
        repo.transition_reservation(reservation["id"], "COMMITTED", "checkout")
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(repo.cancel_checkout, [key] * 3))
    with psycopg.connect(os.environ["INVENTORY_TEST_RUNTIME_DATABASE_URL"]) as db:
        for table, record in [("batches", batch), ("stock_items", item)]:
            assert db.execute(f"SELECT on_hand,reserved FROM {repo.schema}.{table} WHERE id=%s",
                              (record["id"],)).fetchone() == (7, 0)
        assert db.execute(f"SELECT count(*) FROM {repo.schema}.stock_movements "
                          "WHERE stock_item_id=%s AND movement_type='ORDER_CANCEL'",
                          (item["id"],)).fetchone()[0] == int(commit)


@pytest.mark.parametrize("replace,restock", [(True, False), (True, True), (False, True)])
def test_return_once(repository, replace, restock):
    from inventory.api.schemas import ReturnItem

    repo = repository.repository
    item = _stock(repository, f"RETURN-{uuid4().hex[:8]}")
    batch = repo.create_batch(item["id"], BatchCreate(
        lot_number="RET", quantity=7, expires_on=date.today() + timedelta(days=30),
        idempotency_key=f"receipt-{uuid4()}"), "test")
    repository.batch_ids.append(batch["id"])
    key = uuid4()
    ref = f"checkout:{key}"
    reservation = repo.reserve(ReservationCreate(
        idempotency_key=ref, source_reference=ref, lines=[{"sku": item["sku"], "quantity": 3}]
    ), "checkout")
    repository.reservation_ids.append(reservation["id"])
    repo.transition_reservation(reservation["id"], "COMMITTED", "checkout")
    payload = ReturnItem(product_id=item["product_id"], sku=item["sku"], quantity=3,
                         replace=replace, restock=restock)
    with pytest.raises(InventoryConflict):
        repo.process_return(key, payload.model_copy(update={"quantity": 2}))
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda _: repo.process_return(key, payload), range(3)))
    with psycopg.connect(os.environ["INVENTORY_TEST_RUNTIME_DATABASE_URL"]) as db:
        if replace:
            repository.reservation_ids.append(db.execute(
                f"SELECT id FROM {repo.schema}.reservations WHERE idempotency_key=%s",
                (f"return:{reservation['id']}:{item['id']}",)).fetchone()[0])
        for table, record in [("batches", batch), ("stock_items", item)]:
            assert db.execute(f"SELECT on_hand,reserved FROM {repo.schema}.{table} WHERE id=%s",
                              (record["id"],)).fetchone() == (4 + 3 * restock - 3 * replace, 0)

    if replace:
        with pytest.raises(InventoryConflict):
            repo.process_return(key, payload.model_copy(update={"replace": False, "refund": True}))
        rto = payload.model_copy(update={"replace": False, "restock": True, "replacement_shipment": True})
        repo.process_return(key, rto)
        repo.process_return(key, rto)
        assert repo.list_stock(item["sku"])[0]["available"] == 4 + 3 * restock


def test_replacement_shortage_and_refund_conversion(repository):
    from inventory.api.schemas import ReturnItem
    from inventory.domain import ReplacementUnavailable

    repo = repository.repository
    item = _stock(repository, f"SHORT-{uuid4().hex[:8]}")
    batch = repo.create_batch(item["id"], BatchCreate(
        lot_number="SHORT", quantity=1, expires_on=date.today() + timedelta(days=30),
        idempotency_key=f"receipt-{uuid4()}"), "test")
    repository.batch_ids.append(batch["id"])
    key = uuid4()
    ref = f"checkout:{key}"
    original = repo.reserve(ReservationCreate(
        idempotency_key=ref, source_reference=ref, lines=[{"sku": item["sku"], "quantity": 1}]
    ), "checkout")
    repository.reservation_ids.append(original["id"])
    repo.transition_reservation(original["id"], "COMMITTED", "checkout")
    payload = ReturnItem(product_id=item["product_id"], sku=item["sku"], quantity=1,
                         replace=True, restock=True)
    with pytest.raises(ReplacementUnavailable):
        repo.process_return(key, payload)
    for _ in range(2):
        repo.process_return(key, payload.model_copy(update={"replace": False, "refund": True}))
    with pytest.raises(InventoryConflict):
        repo.process_return(key, payload)
    assert repo.list_stock(item["sku"])[0]["available"] == 1
