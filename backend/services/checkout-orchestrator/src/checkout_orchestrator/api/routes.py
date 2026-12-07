from typing import Annotated
from uuid import UUID

import httpx
import jwt
import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException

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
