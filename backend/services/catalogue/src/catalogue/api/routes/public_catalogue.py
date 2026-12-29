from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from catalogue.api.dependencies import storefront_context
from catalogue.repositories.extended_repository import ExtendedRepository
from catalogue.repositories.product_repository import ProductRepository
from catalogue.api.schemas.category import Category
from catalogue.api.schemas.extended import Image
from catalogue.api.schemas.product import Product

router = APIRouter(prefix="/api/v1/store")
StorefrontContext = Annotated[None, Depends(storefront_context)]


def product_repository(
    request: Request, _context: StorefrontContext
) -> ProductRepository:
    return ProductRepository(request.state.tenant_settings)


def extended_repository(
    request: Request, _context: StorefrontContext
) -> ExtendedRepository:
    return ExtendedRepository(request.state.tenant_settings)


@router.get("/categories", response_model=list[Category])
def public_categories(
    repository: Annotated[ProductRepository, Depends(product_repository)],
) -> list[Category]:
    rows = repository.public_categories()
    return [
        Category(id=row[0], name=row[1], slug=row[2], description=row[3], icon_key=row[4])
        for row in rows
    ]


@router.get("/products", response_model=list[Product])
def public_products(
    repository: Annotated[ProductRepository, Depends(product_repository)],
    search: str | None = None,
    category: str | None = Query(default=None, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> list[Product]:
    return repository.list(search, True, limit, offset, category)


@router.get("/products/{product_id}", response_model=Product)
def public_product(
    product_id: UUID,
    repository: Annotated[ProductRepository, Depends(product_repository)],
) -> Product:
    try:
        product = repository.get(product_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Product not found") from exc
    if not product.published:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@router.get("/products/{product_id}/images", response_model=list[Image])
def public_product_images(
    product_id: UUID,
    repository: Annotated[ExtendedRepository, Depends(extended_repository)],
) -> list[Image]:
    try:
        return repository.public_images(product_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Product not found") from exc
