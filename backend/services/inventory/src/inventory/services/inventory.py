from uuid import UUID

from inventory.domain import InventoryConflict, InventoryNotFound

from inventory.repositories.postgres import InventoryRepository
from inventory.api.schemas import (
    AdjustmentCreate,
    BatchCreate,
    BatchStatusUpdate,
    ReservationCreate,
    StockReceiptCreate,
    StockItemCreate,
    WarehouseCreate,
)


class InventoryService:
    def __init__(self, repository: InventoryRepository):
        self.repository = repository

    def availability(self, ids: list[UUID]) -> dict[UUID, bool]:
        return {key: value > 0 for key, value in self.repository.available_quantities(ids).items()}

    def preferences(self):
        return self.repository.preferences()

    def set_batch_tracking(self, enabled: bool):
        return self.repository.set_batch_tracking(enabled)

    def list_warehouses(self): return self.repository.list_warehouses()
    def create_warehouse(self, payload: WarehouseCreate): return self.repository.create_warehouse(payload)
    def list_stock(self, sku: str | None = None): return self.repository.list_stock(sku)
    def available_quantity(self, product_id: UUID, variant_id: UUID | None) -> int:
        return self.repository.available_quantity(product_id, variant_id)
    def create_stock_item(self, payload: StockItemCreate): return self.repository.create_stock_item(payload)
    def adjust(self, stock_item_id: UUID, payload: AdjustmentCreate, actor: str): return self.repository.adjust(stock_item_id, payload, actor)
    def movements(self, stock_item_id: UUID, limit: int): return self.repository.movements(stock_item_id, limit)
    def receive_simple_stock(self, stock_item_id: UUID, payload: StockReceiptCreate, actor: str): return self.repository.receive_simple_stock(stock_item_id, payload, actor)
    def batches(self, stock_item_id: UUID): return self.repository.list_batches(stock_item_id)
    def create_batch(self, stock_item_id: UUID, payload: BatchCreate, actor: str): return self.repository.create_batch(stock_item_id, payload, actor)
    def update_batch_status(self, stock_item_id: UUID, batch_id: UUID, payload: BatchStatusUpdate, actor: str): return self.repository.update_batch_status(stock_item_id, batch_id, payload, actor)
    def dashboard_summary(self): return self.repository.dashboard_summary()
    def alerts(self, alert_type: str, limit: int): return self.repository.alerts(alert_type, limit)
    def reserve(self, payload: ReservationCreate, actor: str): return self.repository.reserve(payload, actor)
    def get_reservation(self, reservation_id: UUID): return self.repository.get_reservation(reservation_id)
    def release(self, reservation_id: UUID, actor: str): return self.repository.transition_reservation(reservation_id, "RELEASED", actor)
    def commit(self, reservation_id: UUID, actor: str): return self.repository.transition_reservation(reservation_id, "COMMITTED", actor)

    def reserve_staff(self, payload: ReservationCreate, actor: str):
        if payload.idempotency_key.startswith("checkout:") or payload.source_reference.startswith("checkout:"):
            raise InventoryConflict("Checkout reservation reference is reserved")
        return self.reserve(payload, actor)

    def reserve_checkout(self, payload: ReservationCreate):
        reference = payload.source_reference
        if not reference.startswith("checkout:") or reference != payload.idempotency_key:
            raise InventoryConflict("Checkout reservation reference required")
        try:
            UUID(reference.removeprefix("checkout:"))
        except ValueError:
            raise InventoryConflict("Invalid checkout reservation reference") from None
        return self.reserve(payload, "checkout")

    def _checkout_reservation(self, reservation_id: UUID):
        reservation = self.get_reservation(reservation_id)
        if (reservation["actor_subject"] != "checkout"
                or reservation["idempotency_key"] != reservation["source_reference"]
                or not reservation["source_reference"].startswith("checkout:")):
            raise InventoryNotFound("Checkout reservation not found")
        return reservation

    def commit_checkout(self, reservation_id: UUID):
        self._checkout_reservation(reservation_id)
        return self.commit(reservation_id, "checkout")

    def release_checkout(self, reservation_id: UUID):
        self._checkout_reservation(reservation_id)
        try:
            return self.release(reservation_id, "checkout")
        except InventoryConflict:
            reservation = self.get_reservation(reservation_id)
            if reservation["status"] == "EXPIRED":
                return reservation
            raise

    def cancel_checkout(self, checkout_id: UUID):
        return self.repository.cancel_checkout(checkout_id)
