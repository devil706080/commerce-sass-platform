from datetime import date
from typing import Annotated, Literal
from uuid import UUID

import httpx
from pydantic import AwareDatetime
from orders.services.cancellation import cancel_order
from orders.repositories.refunds import RefundRepository
from orders.services.refunds import record_refund
from orders.api.schemas import RefundUpdate, Cancellation, DeliveryAction, DeliveryPolicy, ReturnUpdate
from orders.services.delivery import process_delivery
from orders.services.returns import update_return
from fastapi import Request, APIRouter, Depends, Header, HTTPException, Query

from orders.api.dependencies import authorize, authorize_staff
from orders.api.schemas import ReturnPolicy, CustomerRequest, CustomerOrders, FulfilmentUpdate, Order, OrderPage, Purchase
from orders.domain import OrderStatus
from orders.repositories.postgres import OrderRepository, PurchaseConflict, connect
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


EventIds = Annotated[list[UUID], Query(min_length=1, max_length=10)]


@router.get("/api/v1/admin/orders/notification-products")
def staff_products(event_id: EventIds, access=Depends(authorize_staff)):
    return OrderService(*access).notification_products(event_id, None)


@router.get("/_internal/customer-orders/notification-products")
def customer_products(
    event_id: EventIds,
    subject: Annotated[str, Header(alias="X-Customer-Subject", min_length=1, max_length=255)],
    access=Depends(authorize),
):
    return OrderService(*access).notification_products(event_id, subject)


@router.get("/api/v1/admin/orders", response_model=OrderPage)
def list_orders(cursor: UUID | None = None, limit: int = Query(25, ge=1, le=50),
                start: AwareDatetime | None = None, end: AwareDatetime | None = None,
                status: OrderStatus | None = None, order_id: UUID | None = None, access=Depends(authorize_staff)):
    if start and end and start >= end:
        raise HTTPException(422, "Choose a valid date range")
    return OrderService(*access).list_orders(cursor, limit, start, end, status, order_id)


def fulfil_order(access, order_id: UUID, target: OrderStatus | None = None, attempt: int = 1):
    try:
        order = OrderService(*access).fulfil(order_id, target, attempt)
    except PurchaseConflict as error:
        raise HTTPException(409, str(error)) from None
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


@router.post("/api/v1/admin/orders/{order_id}/fulfilment", response_model=Order)
def update_fulfilment(order_id: UUID, update: FulfilmentUpdate, access=Depends(authorize_staff)):
    return fulfil_order(access, order_id, OrderStatus(update.status), update.attempt)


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


def cancel(request, access, order_id, payload, subject=None):
    try:
        actor = subject if subject is not None else request.state.staff_id
        return cancel_order(access, request.state.order_host, order_id, payload.reason, actor, subject)
    except PurchaseConflict as error:
        raise HTTPException(409, str(error)) from None
    except KeyError:
        raise HTTPException(503, "Cancellation unavailable") from None
    except LookupError:
        raise HTTPException(404, "Order not found") from None
    except (httpx.HTTPError, RuntimeError, ValueError):
        raise HTTPException(503, "Refresh the order and retry cancellation") from None


@router.post("/api/v1/admin/orders/{order_id}/cancel")
def cancel_admin(request: Request, order_id: UUID, payload: Cancellation, access=Depends(authorize_staff)):
    return cancel(request, access, order_id, payload)


@router.post("/_internal/customer-orders/{order_id}/cancel")
def cancel_customer(request: Request, order_id: UUID, payload: Cancellation,
                    subject: Annotated[str, Header(alias="X-Customer-Subject", min_length=1, max_length=255)],
                    access=Depends(authorize)):
    if payload.reason in {"Stock unavailable", "Customer requested"}:
        raise HTTPException(422, "Select a customer cancellation reason")
    return cancel(request, access, order_id, payload, subject)


@router.post("/api/v1/admin/orders/{order_id}/returns")
def process_return(request: Request, order_id: UUID, payload: ReturnUpdate, access=Depends(authorize_staff)):
    if not request.state.staff_id:
        raise HTTPException(403, "Staff identity required")
    if payload.stage == "REJECTED" and not payload.reason:
        raise HTTPException(422, "Provide a reason for the customer")
    if (payload.stage == "INSPECTED") != (payload.disposition is not None):
        raise HTTPException(422, "Select a stock disposition only at inspection")
    if payload.stage != "REJECTED" and payload.reason:
        raise HTTPException(422, "Reasons are only accepted for rejection")
    try:
        stage = update_return(access, order_id, payload, request.state.staff_id,
                      request.state.order_host, request.headers.get("authorization"))
    except (httpx.HTTPError, KeyError, ValueError):
        raise HTTPException(503, "Could not confirm the update. Refresh orders and retry.") from None
    except PurchaseConflict as error:
        raise HTTPException(409, str(error)) from None
    except LookupError:
        raise HTTPException(404, "Return request not found") from None
    return {"stage": stage or payload.stage}


@router.post("/api/v1/admin/orders/delivery-policy", response_model=DeliveryPolicy)
def change_policy(policy: DeliveryPolicy, access=Depends(authorize_staff)):
    settings, schema, _ = access
    with connect(settings) as db:
        return {"max_attempts": OrderRepository(db, schema).delivery_limit(policy.max_attempts)}


@router.post("/api/v1/admin/orders/{order_id}/delivery")
def delivery(request: Request, order_id: UUID, payload: DeliveryAction, access=Depends(authorize_staff)):
    if not request.state.staff_id:
        raise HTTPException(403, "Staff identity required")
    inspection = payload.action == "INSPECT"
    if ((payload.action == "FAIL") != bool(payload.reason)
            or inspection != bool(payload.sku) or inspection != bool(payload.disposition)):
        raise HTTPException(422, "Check the failure reason or inspection fields")
    try:
        status = process_delivery(access, order_id, payload, request.state.staff_id,
                                  request.state.order_host, request.headers.get("authorization"))
        return {"status": status}
    except PurchaseConflict as error:
        raise HTTPException(409, str(error)) from None
    except (httpx.HTTPError, KeyError, ValueError):
        raise HTTPException(503, "Could not confirm the update. Refresh and retry.") from None
    except LookupError:
        raise HTTPException(404, "Order or item unavailable") from None


@router.get("/api/v1/admin/orders/refunds")
def refunds(request: Request, cursor: UUID | None = None, limit: int = Query(10, ge=1, le=50),
            start: AwareDatetime | None = None, end: AwareDatetime | None = None,
            stage: Literal["PENDING", "APPROVED", "REJECTED", "PROCESSING", "COMPLETED"] | None = None,
            access=Depends(authorize_staff)):
    if not request.state.staff_id:
        raise HTTPException(403, "Staff identity required")
    if start and end and start >= end:
        raise HTTPException(422, "Choose a valid date range")
    settings, schema, _ = access
    with connect(settings) as db:
        rows = RefundRepository(db, schema).page(request.state.staff_id, cursor, start, end, stage, limit + 1)
    return {"items": rows[:limit], "next_cursor": rows[limit-1]["id"] if len(rows) > limit else None}


@router.post("/api/v1/admin/orders/refunds/{refund_id}")
def update_refund(request: Request, refund_id: UUID, payload: RefundUpdate, access=Depends(authorize_staff)):
    if not request.state.staff_id:
        raise HTTPException(403, "Staff identity required")
    if (payload.stage == "REJECTED") != bool(payload.reason):
        raise HTTPException(422, "Provide a customer-facing reason only when declining.")
    if (payload.stage == "COMPLETED") != bool(payload.reference):
        raise HTTPException(422, "Provide a payout reference only when recording payment.")
    try:
        record_refund(access, refund_id, request.state.staff_id, payload)
    except LookupError:
        raise HTTPException(404, "Refund not found") from None
    except PurchaseConflict as error:
        raise HTTPException(409, str(error)) from None
    return {"stage": payload.stage}
