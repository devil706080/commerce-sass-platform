import hashlib
import json
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from pricing_promotions.api.schemas import (
    BasePriceInput,
    OfferInput,
    PriceSnapshotResponse,
    QuoteRequest,
    QuoteResponse,
    ResolveRequest,
    ScheduleCreate,
    ScheduleResponse,
)
from pricing_promotions.application.service import PricingService
from pricing_promotions.dependencies.auth import AdminPrincipal, require_admin
from pricing_promotions.dependencies.tenant import (
    TenantRequestContext,
    require_admin_context,
    require_storefront_context,
)
from pricing_promotions.domain.models import RequestedItem, ScheduleCommand
from pricing_promotions.errors import PriceNotFound, PricingConflict
from pricing_promotions.infrastructure.repository import PostgresPricingRepository

router = APIRouter(prefix="/api/v1", tags=["pricing"])


def _hash(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(encoded).hexdigest()


def _service(context: TenantRequestContext) -> PricingService:
    return PricingService(
        PostgresPricingRepository(context.settings),
        quote_ttl_seconds=context.settings.quote_ttl_seconds,
    )


@router.put("/base-prices", response_model=ScheduleResponse)
def set_base_price(
    payload: BasePriceInput,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=160)],
    context: Annotated[TenantRequestContext, Depends(require_admin_context)],
    principal: Annotated[AdminPrincipal, Depends(require_admin)],
) -> ScheduleResponse:
    try:
        schedule = _service(context).create_schedule(
            ScheduleCommand(
                **payload.model_dump(),
                valid_from=datetime.now(UTC),
                valid_until=None,
                price_kind="BASE",
            ),
            idempotency_key=idempotency_key,
            request_hash=_hash({"operation": "base", **payload.model_dump(mode="json")}),
            subject=principal.subject,
        )
    except PricingConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return ScheduleResponse.model_validate(schedule)


@router.post("/offers", response_model=ScheduleResponse)
def create_offer(
    payload: OfferInput,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=160)],
    context: Annotated[TenantRequestContext, Depends(require_admin_context)],
    principal: Annotated[AdminPrincipal, Depends(require_admin)],
) -> ScheduleResponse:
    try:
        schedule = _service(context).create_schedule(
            ScheduleCommand(**payload.model_dump(), price_kind="OFFER"),
            idempotency_key=idempotency_key,
            request_hash=_hash({"operation": "offer", **payload.model_dump(mode="json")}),
            subject=principal.subject,
        )
    except PricingConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return ScheduleResponse.model_validate(schedule)


@router.post("/offers/{offer_id}/stop", response_model=ScheduleResponse)
def stop_offer(
    offer_id: UUID,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=160)],
    context: Annotated[TenantRequestContext, Depends(require_admin_context)],
    principal: Annotated[AdminPrincipal, Depends(require_admin)],
) -> ScheduleResponse:
    try:
        schedule = _service(context).stop_offer(
            offer_id,
            idempotency_key=idempotency_key,
            subject=principal.subject,
        )
    except PricingConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return ScheduleResponse.model_validate(schedule)


@router.put("/offers/{offer_id}", response_model=ScheduleResponse)
def edit_offer(
    offer_id: UUID,
    payload: OfferInput,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=160)],
    context: Annotated[TenantRequestContext, Depends(require_admin_context)],
    principal: Annotated[AdminPrincipal, Depends(require_admin)],
) -> ScheduleResponse:
    try:
        schedule = _service(context).replace_offer(
            offer_id,
            ScheduleCommand(**payload.model_dump(), price_kind="OFFER"),
            idempotency_key=idempotency_key,
            request_hash=_hash(
                {
                    "operation": "edit-offer",
                    "offer_id": str(offer_id),
                    **payload.model_dump(mode="json"),
                }
            ),
            subject=principal.subject,
        )
    except PricingConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return ScheduleResponse.model_validate(schedule)


@router.post("/prices", response_model=ScheduleResponse)
def create_price_schedule(
    payload: ScheduleCreate,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=160)],
    context: Annotated[TenantRequestContext, Depends(require_admin_context)],
    principal: Annotated[AdminPrincipal, Depends(require_admin)],
) -> ScheduleResponse:
    command = ScheduleCommand(**payload.model_dump())
    try:
        schedule = _service(context).create_schedule(
            command,
            idempotency_key=idempotency_key,
            request_hash=_hash(payload.model_dump(mode="json")),
            subject=principal.subject,
        )
    except PricingConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return ScheduleResponse.model_validate(schedule)


@router.get("/prices", response_model=list[ScheduleResponse])
def list_price_schedules(
    context: Annotated[TenantRequestContext, Depends(require_admin_context)],
    _principal: Annotated[AdminPrincipal, Depends(require_admin)],
    product_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> list[ScheduleResponse]:
    schedules = _service(context).list_schedules(
        product_id=product_id,
        limit=limit,
        offset=offset,
    )
    return [ScheduleResponse.model_validate(schedule) for schedule in schedules]


@router.post("/prices/resolve", response_model=list[PriceSnapshotResponse])
def resolve_prices(
    payload: ResolveRequest,
    context: Annotated[TenantRequestContext, Depends(require_storefront_context)],
) -> list[PriceSnapshotResponse]:
    items = tuple(RequestedItem(item.product_id, item.variant_id) for item in payload.items)
    try:
        snapshots = _service(context).resolve(items, currency=payload.currency)
    except PriceNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    return [PriceSnapshotResponse.model_validate(snapshot) for snapshot in snapshots]


@router.post("/quotes", response_model=QuoteResponse)
def create_quote(
    payload: QuoteRequest,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=160)],
    context: Annotated[TenantRequestContext, Depends(require_storefront_context)],
) -> QuoteResponse:
    items = tuple(
        RequestedItem(item.product_id, item.variant_id, item.quantity) for item in payload.items
    )
    try:
        quote = _service(context).quote(
            items,
            currency=payload.currency,
            idempotency_key=idempotency_key,
            request_hash=_hash(payload.model_dump(mode="json")),
        )
    except PriceNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except PricingConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return QuoteResponse.model_validate(quote)
