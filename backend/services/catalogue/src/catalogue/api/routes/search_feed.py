from hmac import compare_digest
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from psycopg.conninfo import conninfo_to_dict

from catalogue.api.dependencies import storefront_context
from catalogue.repositories.search_feed import read_changes


def require_indexer(request: Request, authorization: str = Header("")) -> None:
    token = request.app.state.settings.search_feed_token
    if len(token) < 32 or not compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(403, "Indexer authorization required")


router = APIRouter(
    prefix="/_internal/v1/search",
    include_in_schema=False,
    dependencies=[Depends(require_indexer), Depends(storefront_context)],
)


@router.get("/changes")
def changes(
    request: Request,
    response: Response,
    after: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    limit: Annotated[int, Query(ge=1, le=250)] = 100,
) -> dict:
    settings = request.state.tenant_settings
    try:
        tenant_id = UUID(request.state.tenant_id)
        database = f"t_{tenant_id.hex}"
        address = conninfo_to_dict(settings.database_url)
        schema = request.app.state.settings.schema_name
        if (
            address["dbname"] != database
            or settings.schema_name != schema
            or address["user"] != f"{database}_{schema}_rt"
        ):
            raise ValueError
    except (ValueError, KeyError, psycopg.Error):
        raise HTTPException(403, "Invalid Catalogue identity") from None

    response.headers["Cache-Control"] = "no-store"
    try:
        return read_changes(settings, tenant_id, after, limit)
    except psycopg.Error:
        raise HTTPException(503, "Search feed unavailable", headers={"Retry-After": "5"}) from None
