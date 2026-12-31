from typing import Annotated
from uuid import UUID

import httpx
import jwt
import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException, Query

from checkout_orchestrator.api.dependencies import Config, access
from checkout_orchestrator.api.schemas import CheckoutRequest, CheckoutResponse, ReviewLine
from checkout_orchestrator.domain import CheckoutConflict
from checkout_orchestrator.repositories.postgres import CheckoutRepository, connect
from checkout_orchestrator.services.checkout import CheckoutService
from checkout_orchestrator.services.commerce import CommerceGateway


router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok"}


def view(checkout):
    quote = checkout.state.get("quote", {})
    payment_method = checkout.request.get("payment_method")
    cod_confirmed = checkout.state.get("cod_confirmed", False)
    names = {(item["product_id"], item["variant_id"]): item["name"] for item in quote.get("cart_lines", ())}
    return CheckoutResponse(
        id=checkout.id, stage=checkout.stage, currency=quote.get("currency"),
        order_id=checkout.state.get("order_id") if payment_method != "COD" or cod_confirmed else None,
        payment_method=payment_method,
        cod_confirmed=cod_confirmed,
        total_minor=quote.get("total_minor"), delivery_minor=checkout.state.get("delivery_minor"),
        lines=tuple(ReviewLine(name=names[(line["product_id"], line["variant_id"])],
                               quantity=line["quantity"], line_total_minor=line["line_total_minor"])
                    for line in quote.get("lines", ())),
    )


@router.post("/api/v1/checkouts", status_code=201, response_model=CheckoutResponse)
def prepare_checkout(
    payload: CheckoutRequest, config: Config,
    request_key: Annotated[UUID, Header(alias="Idempotency-Key")],
    principal=Depends(access),
):
    tenant, subject, token = principal
    try:
        with connect(config, tenant) as database, httpx.Client(timeout=5) as client:
            service = CheckoutService(CheckoutRepository(database, tenant.schema),
                                      CommerceGateway(client, config, tenant, token))
            purchase = payload.model_dump(mode="json", exclude_none=True)
            if tenant.id in config.checkout_cod_tenant_ids:
                purchase["payment_method"] = "COD"
            return view(service.prepare(request_key, subject, purchase))
    except CheckoutConflict as error:
        raise HTTPException(409, str(error)) from None
    except (psycopg.Error, httpx.HTTPError, jwt.PyJWTError, OSError, KeyError, ValueError):
        raise HTTPException(503, "Checkout is temporarily unavailable") from None


@router.get("/api/v1/checkouts/{checkout_id}", response_model=CheckoutResponse)
def get_checkout(checkout_id: UUID, config: Config, principal=Depends(access)):
    tenant, subject, _token = principal
    try:
        with connect(config, tenant) as database:
            return view(CheckoutRepository(database, tenant.schema).get(checkout_id, subject))
    except CheckoutConflict:
        raise HTTPException(404, "Checkout session unavailable") from None
    except (psycopg.Error, OSError, KeyError, ValueError):
        raise HTTPException(503, "Checkout is temporarily unavailable") from None

@router.post("/api/v1/checkouts/{checkout_id}/confirm", response_model=CheckoutResponse)
def confirm_checkout(checkout_id: UUID, config: Config, principal=Depends(access)):
    tenant, subject, token = principal
    try:
        with connect(config, tenant) as database, httpx.Client(timeout=5) as client:
            service = CheckoutService(CheckoutRepository(database, tenant.schema),
                                      CommerceGateway(client, config, tenant, token))
            return view(service.confirm(checkout_id, subject))
    except CheckoutConflict as error:
        raise HTTPException(409, str(error)) from None
    except (psycopg.Error, httpx.HTTPError, jwt.PyJWTError, OSError, KeyError, ValueError):
        raise HTTPException(503, "Checkout confirmation is temporarily unavailable") from None


@router.get("/api/v1/customer-orders/notification-products")
def notification_products(config: Config, event_id: Annotated[list[UUID], Query(min_length=1, max_length=10)],
                          principal=Depends(access)):
    tenant, subject, token = principal
    try:
        with httpx.Client(timeout=5) as client:
            return CommerceGateway(client, config, tenant, token).notification_products(subject, event_id)
    except (httpx.HTTPError, CheckoutConflict):
        raise HTTPException(503, "Order products unavailable") from None


@router.get("/api/v1/customer-orders")
def customer_orders(config: Config, order_id: UUID | None = None, cursor: UUID | None = None,
                    q: str = "", days: int = 0, unshipped: bool = False, principal=Depends(access)):
    tenant, subject, token = principal
    try:
        with httpx.Client(timeout=5) as client:
            return CommerceGateway(client, config, tenant, token).customer_orders(subject, order_id, cursor, q, days, unshipped)
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 404:
            raise HTTPException(404, "Order not found") from None
        raise HTTPException(503, "Order history unavailable") from None
    except (httpx.HTTPError, CheckoutConflict):
        raise HTTPException(503, "Order history unavailable") from None


@router.post("/api/v1/customer-orders/{order_id}/requests", status_code=201)
def order_request(order_id: UUID, payload: dict, config: Config, principal=Depends(access)):
    return forward_action(order_id, payload, config, principal, "requests")


@router.post("/api/v1/customer-orders/{order_id}/cancel")
def cancel_order(order_id: UUID, payload: dict, config: Config, principal=Depends(access)):
    return forward_action(order_id, payload, config, principal, "cancel")


def forward_action(order_id, payload, config, principal, action):
    tenant, subject, token = principal
    try:
        with httpx.Client(timeout=5) as client:
            gateway = CommerceGateway(client, config, tenant, token)
            result = client.post(f"{str(config.orders_api_internal_url).rstrip('/')}/_internal/customer-orders/{order_id}/{action}",
                                 json=payload, headers={
                                     "X-Customer-Subject": subject,
                                     "X-Tenant-Context": gateway.context("orders", "orders-api", "checkout"),
                                     "X-Orders-Checkout-Token": config.orders_checkout_token.get_secret_value(),
                                 })
            if result.status_code in (404, 409, 422):
                if action == "cancel":
                    raise HTTPException(result.status_code, "Cancellation unavailable. Refresh your orders.")
                raise HTTPException(result.status_code, "Order request unavailable or already submitted")
            result.raise_for_status()
            return result.json()
    except (httpx.HTTPError, CheckoutConflict):
        raise HTTPException(503, "Order requests temporarily unavailable") from None


@router.get("/api/v1/products/review-summaries")
def review_summaries(config: Config, context: Annotated[str, Header(alias="X-Tenant-Context")],
                     product_id: list[UUID] = Query(min_length=1, max_length=100)):
    return _reviews(config, context, "review-summaries", {"product_id": [str(key) for key in product_id]})


@router.get("/api/v1/products/{product_id}/reviews")
def product_reviews(product_id: UUID, config: Config, context: Annotated[str, Header(alias="X-Tenant-Context")],
                    rating: int | None = None, since: str | None = None, sort: str = "recent", offset: int = 0):
    filters = dict(rating=rating, since=since, sort=sort, offset=offset)
    return _reviews(config, context, f"{product_id}/reviews", {k: v for k, v in filters.items() if v is not None})


def _reviews(config, context, path, params):
    from checkout_orchestrator.core.security import checkout_tenant
    try:
        tenant = checkout_tenant(context,config)
        with httpx.Client(timeout=5) as client:
            gateway = CommerceGateway(client,config,tenant,None)
            result = client.get(f"{str(config.orders_api_internal_url).rstrip('/')}/_internal/products/{path}",
                headers={"X-Tenant-Context":gateway.context("orders","orders-api","checkout"),
                         "X-Orders-Checkout-Token":config.orders_checkout_token.get_secret_value()},
                params=params)
            if result.status_code == 422:
                raise HTTPException(422,"Invalid review filter")
            result.raise_for_status()
            return result.json()
    except (ValueError,PermissionError,jwt.PyJWTError):
        raise HTTPException(403,"Store context unavailable") from None
    except (httpx.HTTPError,CheckoutConflict):
        raise HTTPException(503,"Reviews unavailable") from None
