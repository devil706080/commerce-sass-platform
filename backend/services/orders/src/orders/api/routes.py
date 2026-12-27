from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from orders.api.dependencies import authorize, authorize_staff
from orders.api.schemas import ReturnPolicy, CustomerRequest, CustomerOrders, FulfilmentUpdate, Order, OrderPage, Purchase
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


@router.get("/_internal/customer-orders", response_model=CustomerOrders)
def customer_orders(
    subject: Annotated[str, Header(alias="X-Customer-Subject", min_length=1, max_length=255)],
    order_id: UUID | None = None, cursor: UUID | None = None,
    q: str = Query("", max_length=100), days: int = Query(0, ge=0, le=3650), unshipped: bool = False,
    limit: int = Query(15, ge=1, le=30), access=Depends(authorize),
):
    page = OrderService(*access).customer_orders(subject, order_id, cursor, limit, q, days, unshipped)
    if order_id and not page["items"]:
        raise HTTPException(404, "Order not found")
    return page


@router.post("/_internal/customer-orders/{order_id}/requests", status_code=201)
def submit_customer_request(order_id: UUID, payload: CustomerRequest,
                            subject: Annotated[str, Header(alias="X-Customer-Subject")],
                            access=Depends(authorize)):
    if (payload.kind in ("product_review","delivery_feedback")) != (payload.rating is not None):
        raise HTTPException(422, "Select a rating for product reviews and delivery feedback")
    if not payload.message.strip():
        raise HTTPException(422, "Enter a review or request message")
    try:
        if not OrderService(*access).submit_request(order_id, subject, payload.model_dump()):
            raise HTTPException(404, "Order or item unavailable")
    except PurchaseConflict as error:
        raise HTTPException(409, str(error)) from None
    return {"status": "received"}


@router.get("/_internal/products/review-summaries")
def review_summaries(product_id: list[UUID] = Query(min_length=1, max_length=100), access=Depends(authorize)):
    return OrderService(*access).review_summaries(product_id)


@router.get("/_internal/products/{product_id}/reviews")
def product_reviews(product_id: UUID, rating: int | None = Query(None,ge=1,le=5), since: date | None = None,
                    sort: Literal["recent","oldest","highest","lowest"]="recent", offset: int = Query(0,ge=0),
                    access=Depends(authorize)):
    return OrderService(*access).reviews(product_id,rating,since,sort,offset)


@router.get("/api/v1/admin/orders/return-policy/{product_id}",response_model=ReturnPolicy)
def return_policy(product_id: UUID, access=Depends(authorize_staff)):
    return OrderService(*access).return_policy(product_id)


@router.put("/api/v1/admin/orders/return-policy/{product_id}",response_model=ReturnPolicy)
def save_return_policy(product_id: UUID, policy: ReturnPolicy, access=Depends(authorize_staff)):
    return OrderService(*access).return_policy(product_id,policy.return_days)
