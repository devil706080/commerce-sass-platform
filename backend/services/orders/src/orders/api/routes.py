from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from orders.api.dependencies import authorize, authorize_staff
from orders.api.schemas import FulfilmentUpdate, Order, OrderPage, Purchase
from orders.domain import OrderStatus
from orders.repositories.postgres import PurchaseConflict
from orders.services.orders import OrderService

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok"}


@router.post("/api/v1/orders", response_model=Order, status_code=201)
def create_order(
    purchase: Purchase,
    request_key: Annotated[UUID, Header(alias="Idempotency-Key")],
    access=Depends(authorize),
):
    try:
        snapshot = purchase.model_dump(mode="json", exclude={"reservation_expires_at"})
        if purchase.delivery_address is None:
            snapshot.pop("delivery_address")
        if purchase.payment_method is None:
            snapshot.pop("payment_method")
        return OrderService(*access).create(
            purchase.quote_id, snapshot, request_key, purchase.reservation_expires_at,
        )
    except PurchaseConflict as error:
        raise HTTPException(409, str(error)) from None


@router.get("/api/v1/orders/{order_id}", response_model=Order)
def get_order(order_id: UUID, access=Depends(authorize)):
    order = OrderService(*access).get(order_id)
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


@router.post("/api/v1/orders/{order_id}/confirm-cod", response_model=Order)
def confirm_cod(order_id: UUID, access=Depends(authorize)):
    try:
        order = OrderService(*access).confirm_cod(order_id)
    except PurchaseConflict as error:
        raise HTTPException(409, str(error)) from None
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


@router.get("/api/v1/admin/orders", response_model=OrderPage)
def list_orders(cursor: UUID | None = None, limit: int = Query(25, ge=1, le=50), access=Depends(authorize_staff)):
    return OrderService(*access).list_orders(cursor, limit)


def fulfil_order(access, order_id: UUID, target: OrderStatus | None = None):
    try:
        order = OrderService(*access).fulfil(order_id, target)
    except PurchaseConflict as error:
        raise HTTPException(409, str(error)) from None
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


@router.post("/api/v1/admin/orders/{order_id}/fulfilment", response_model=Order)
def update_fulfilment(order_id: UUID, update: FulfilmentUpdate, access=Depends(authorize_staff)):
    return fulfil_order(access, order_id, OrderStatus(update.status))


@router.post("/api/v1/admin/orders/{order_id}/collect-cash", response_model=Order)
def collect_cash(order_id: UUID, access=Depends(authorize_staff)):
    return fulfil_order(access, order_id)
