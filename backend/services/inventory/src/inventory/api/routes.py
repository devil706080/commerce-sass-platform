from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from inventory.core.security import InventoryIdentity
from inventory.domain import InventoryConflict, InventoryNotFound, ReplacementUnavailable
from inventory.repositories.postgres import InventoryRepository
from inventory.api.schemas import (
    AdjustmentCreate,
    Batch,
    BatchCreate,
    BatchStatusUpdate,
    InventoryAlert,
    InventoryPreferences,
    InventoryDashboardSummary,
    Movement,
    Reservation,
    ReservationCreate,
    ReturnItem,
    StockItem,
    StockItemCreate,
    StockReceiptCreate,
    Warehouse,
    WarehouseCreate,
)
from inventory.services.inventory import InventoryService
from inventory.api.dependencies import availability_context, cancellation_context, checkout_reservation_context, inventory_context, return_context

router = APIRouter(prefix="/api/v1")


def service(request: Request, _identity: InventoryIdentity = Depends(inventory_context)) -> InventoryService:
    return InventoryService(InventoryRepository(request.state.tenant_settings))


def availability_service(request: Request, _context=Depends(availability_context)) -> InventoryService:
    return InventoryService(InventoryRepository(request.state.tenant_settings))


@router.get("/store/availability", response_model=dict[UUID, bool])
def store_stock(
    product_id: list[UUID] = Query(min_length=1, max_length=100),
    inventory: InventoryService = Depends(availability_service),
):
    return inventory.availability(product_id)


@router.get("/store/availability/{product_id}", response_model=dict[str, int])
def store_availability(
    product_id: UUID,
    variant_id: UUID | None = None,
    inventory: InventoryService = Depends(availability_service),
) -> dict[str, int]:
    return {"available_quantity": inventory.available_quantity(product_id, variant_id)}


def translate(operation):
    try: return operation()
    except InventoryNotFound as exc: raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InventoryConflict as exc: raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/preferences", response_model=InventoryPreferences)
def preferences(inventory: InventoryService = Depends(service)):
    return inventory.preferences()


@router.put("/preferences", response_model=InventoryPreferences)
def update_preferences(payload: InventoryPreferences, inventory: InventoryService = Depends(service)):
    return inventory.set_batch_tracking(payload.batch_tracking_enabled)


@router.get("/warehouses", response_model=list[Warehouse])
def warehouses(inventory: InventoryService = Depends(service)): return inventory.list_warehouses()


@router.post("/warehouses", response_model=Warehouse, status_code=201)
def create_warehouse(payload: WarehouseCreate, inventory: InventoryService = Depends(service)): return translate(lambda: inventory.create_warehouse(payload))


@router.get("/stock-items", response_model=list[StockItem])
def stock_items(sku: str | None = Query(default=None, max_length=100), inventory: InventoryService = Depends(service)): return inventory.list_stock(sku)


@router.get("/availability/{sku}", response_model=list[StockItem])
def availability(sku: str, inventory: InventoryService = Depends(service)): return inventory.list_stock(sku)


@router.post("/stock-items", response_model=StockItem, status_code=201)
def create_stock_item(payload: StockItemCreate, inventory: InventoryService = Depends(service)): return translate(lambda: inventory.create_stock_item(payload))


@router.post("/stock-items/{stock_item_id}/adjustments", response_model=Movement, status_code=201)
def adjust(stock_item_id: UUID, payload: AdjustmentCreate, identity: InventoryIdentity = Depends(inventory_context), inventory: InventoryService = Depends(service)): return translate(lambda: inventory.adjust(stock_item_id, payload, identity.subject))


@router.get("/stock-items/{stock_item_id}/movements", response_model=list[Movement])
def movements(stock_item_id: UUID, limit: int = Query(50, ge=1, le=200), inventory: InventoryService = Depends(service)): return inventory.movements(stock_item_id, limit)


@router.post("/stock-items/{stock_item_id}/receipts", response_model=Movement, status_code=201)
def receive_simple_stock(
    stock_item_id: UUID,
    payload: StockReceiptCreate,
    identity: InventoryIdentity = Depends(inventory_context),
    inventory: InventoryService = Depends(service),
):
    return translate(
        lambda: inventory.receive_simple_stock(stock_item_id, payload, identity.subject)
    )


@router.get("/stock-items/{stock_item_id}/batches", response_model=list[Batch])
def batches(stock_item_id: UUID, inventory: InventoryService = Depends(service)):
    return inventory.batches(stock_item_id)


@router.post("/stock-items/{stock_item_id}/batches", response_model=Batch, status_code=201)
def create_batch(
    stock_item_id: UUID,
    payload: BatchCreate,
    identity: InventoryIdentity = Depends(inventory_context),
    inventory: InventoryService = Depends(service),
):
    return translate(lambda: inventory.create_batch(stock_item_id, payload, identity.subject))


@router.patch("/stock-items/{stock_item_id}/batches/{batch_id}/status", response_model=Batch)
def update_batch_status(
    stock_item_id: UUID,
    batch_id: UUID,
    payload: BatchStatusUpdate,
    identity: InventoryIdentity = Depends(inventory_context),
    inventory: InventoryService = Depends(service),
):
    return translate(
        lambda: inventory.update_batch_status(stock_item_id, batch_id, payload, identity.subject)
    )


@router.get("/dashboard/summary", response_model=InventoryDashboardSummary)
def dashboard_summary(inventory: InventoryService = Depends(service)):
    return inventory.dashboard_summary()


@router.get("/alerts", response_model=list[InventoryAlert])
def alerts(
    type: str = Query(pattern="^(LOW_STOCK|OUT_OF_STOCK|EXPIRING)$"),
    limit: int = Query(default=20, ge=1, le=100),
    inventory: InventoryService = Depends(service),
):
    return inventory.alerts(type, limit)


@router.post("/reservations", response_model=Reservation, status_code=201)
def reserve(payload: ReservationCreate, identity: InventoryIdentity = Depends(inventory_context), inventory: InventoryService = Depends(service)): return translate(lambda: inventory.reserve_staff(payload, identity.subject))


@router.get("/reservations/{reservation_id}", response_model=Reservation)
def reservation(reservation_id: UUID, inventory: InventoryService = Depends(service)): return translate(lambda: inventory.get_reservation(reservation_id))


@router.post("/reservations/{reservation_id}/release", response_model=Reservation)
def release(reservation_id: UUID, identity: InventoryIdentity = Depends(inventory_context), inventory: InventoryService = Depends(service)): return translate(lambda: inventory.release(reservation_id, identity.subject))


@router.post("/reservations/{reservation_id}/commit", response_model=Reservation)
def commit(reservation_id: UUID, identity: InventoryIdentity = Depends(inventory_context), inventory: InventoryService = Depends(service)): return translate(lambda: inventory.commit(reservation_id, identity.subject))

def reservation_service(
    request: Request, _context: None = Depends(checkout_reservation_context),
) -> InventoryService:
    return InventoryService(InventoryRepository(request.state.tenant_settings))


@router.post("/checkout/reservations", response_model=Reservation, status_code=201)
def reserve_checkout(payload: ReservationCreate, inventory: InventoryService = Depends(reservation_service)):
    return translate(lambda: inventory.reserve_checkout(payload))


@router.post("/checkout/reservations/{reservation_id}/release", response_model=Reservation)
def release_checkout(reservation_id: UUID, inventory: InventoryService = Depends(reservation_service)):
    return translate(lambda: inventory.release_checkout(reservation_id))


@router.post("/checkout/reservations/{reservation_id}/commit", response_model=Reservation)
def commit_checkout(reservation_id: UUID, inventory: InventoryService = Depends(reservation_service)):
    return translate(lambda: inventory.commit_checkout(reservation_id))


@router.post("/internal/tenants/{tenant_id}/checkouts/{checkout_id}/cancel", status_code=204)
def cancel_checkout(request: Request, checkout_id: UUID, _context=Depends(cancellation_context)):
    inventory = InventoryService(InventoryRepository(request.state.tenant_settings))
    translate(lambda: inventory.cancel_checkout(checkout_id))


@router.post("/internal/tenants/{tenant_id}/checkouts/{checkout_id}/returns", status_code=204)
def process_return(request: Request, checkout_id: UUID, payload: ReturnItem, _context=Depends(return_context)):
    repo = InventoryRepository(request.state.tenant_settings)
    if payload.refund and payload.replace:
        raise HTTPException(422, "Select one resolution")
    try:
        repo.process_return(checkout_id, payload)
    except ReplacementUnavailable:
        raise HTTPException(409, detail="REPLACEMENT_OUT_OF_STOCK") from None
    except InventoryConflict as error:
        raise HTTPException(409, detail=str(error)) from None
