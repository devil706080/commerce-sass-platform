from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from cart.services.commerce import HttpCommerceGateway

from cart.domain import CartConflict, CartForbidden, CartNotFound, CartUnavailable
from cart.repositories.postgres import CartRepository
from cart.api.schemas import Cart, CartCreated, CartLineCreate, CartLineUpdate, CompletePurchase, MergeRequest, SavedLineUpdate
from cart.api.dependencies import Principal, checkout_context, request_context
from cart.core.security import request_hash
from cart.services.cart import CartService


router = APIRouter(prefix="/api/v1/carts")


def service(request: Request) -> CartService:
    gateway = HttpCommerceGateway(request.app.state.commerce_client, request.app.state.settings,
                                  request.state.tenant_hostname, request.state.tenant_id)
    return CartService(CartRepository(request.state.tenant_settings), gateway)


def translated(operation):
    try: return operation()
    except CartNotFound as exc: raise HTTPException(404, str(exc)) from exc
    except CartForbidden as exc: raise HTTPException(403, str(exc)) from exc
    except CartConflict as exc: raise HTTPException(409, str(exc)) from exc
    except CartUnavailable as exc: raise HTTPException(503, str(exc)) from exc


@router.post("", response_model=CartCreated, status_code=201)
def create_cart(principal: Principal = Depends(request_context), carts: CartService = Depends(service)):
    cart, token = carts.create(principal.subject)
    return CartCreated(cart=cart, guest_token=token)


@router.get("/{cart_id}", response_model=Cart)
def get_cart(cart_id: UUID, principal: Principal = Depends(request_context), guest: Annotated[str | None, Header(alias="X-Guest-Cart-Token")] = None, carts: CartService = Depends(service)):
    return translated(lambda: carts.get(cart_id, principal.subject, guest))


@router.post("/{cart_id}/lines", response_model=Cart)
def add_line(cart_id: UUID, payload: CartLineCreate, idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=160)], principal: Principal = Depends(request_context), guest: Annotated[str | None, Header(alias="X-Guest-Cart-Token")] = None, carts: CartService = Depends(service)):
    values = payload.model_dump(mode="json")
    if not payload.saved_for_later:
        values.pop("saved_for_later")  # Preserve hashes for retries from older clients.
    digest = request_hash(values)
    return translated(lambda: carts.add(
        cart_id, payload.product_id, payload.variant_id, payload.quantity,
        principal.subject, guest, idempotency_key, digest, saved=payload.saved_for_later,
    ))


@router.patch("/{cart_id}/lines/{line_id}", response_model=Cart)
def update_line(cart_id: UUID, line_id: UUID, payload: CartLineUpdate | SavedLineUpdate, idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=160)], principal: Principal = Depends(request_context), guest: Annotated[str | None, Header(alias="X-Guest-Cart-Token")] = None, carts: CartService = Depends(service)):
    digest = request_hash({"line_id": line_id, **payload.model_dump(mode="json")})
    if isinstance(payload, SavedLineUpdate):
        return translated(lambda: carts.set_saved(cart_id, line_id, payload.saved_for_later, principal.subject, guest, idempotency_key, digest))
    return translated(lambda: carts.update(cart_id, line_id, payload.quantity, principal.subject, guest, idempotency_key, digest))


@router.delete("/{cart_id}/lines/{line_id}", response_model=Cart)
def remove_line(cart_id: UUID, line_id: UUID, principal: Principal = Depends(request_context), guest: Annotated[str | None, Header(alias="X-Guest-Cart-Token")] = None, carts: CartService = Depends(service)):
    return translated(lambda: carts.remove(cart_id, line_id, principal.subject, guest))


@router.delete("/{cart_id}/lines", status_code=204)
def clear_cart(cart_id: UUID, principal: Principal = Depends(request_context), guest: Annotated[str | None, Header(alias="X-Guest-Cart-Token")] = None, carts: CartService = Depends(service)):
    translated(lambda: carts.clear(cart_id, principal.subject, guest)); return Response(status_code=204)


@router.post("/merge", response_model=Cart)
def merge_cart(payload: MergeRequest, principal: Principal = Depends(request_context), carts: CartService = Depends(service)):
    return translated(lambda: carts.merge(payload.guest_cart_id, payload.guest_token, principal.subject))


@router.post("/{cart_id}/complete-purchase", status_code=204, dependencies=[Depends(checkout_context)])
def complete_purchase(cart_id: UUID, payload: CompletePurchase, carts: CartService = Depends(service)):
    translated(lambda: carts.complete_purchase(cart_id, payload))
