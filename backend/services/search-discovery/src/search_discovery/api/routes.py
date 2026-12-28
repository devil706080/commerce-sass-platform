from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from search_discovery.api.dependencies import storefront
from search_discovery.api.schemas.search import Results, SearchQuery
from search_discovery.core.security import Tenant
from search_discovery.repositories.search import IndexUnavailable, StaleCursor
from search_discovery.services.search import InvalidSearch, find_products

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/api/v1/search/products")
def products(
    response: Response,
    tenant: Annotated[Tenant, Depends(storefront)],
    query: Annotated[SearchQuery, Query()],
) -> Results:
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return find_products(tenant, query)
    except StaleCursor as error:
        raise HTTPException(409, str(error)) from None
    except InvalidSearch as error:
        raise HTTPException(422, str(error)) from None
    except (IndexUnavailable, psycopg.Error, OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "Search unavailable") from None
