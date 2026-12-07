from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException

from orders.api.dependencies import authorize
from orders.api.schemas import Order, Purchase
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
