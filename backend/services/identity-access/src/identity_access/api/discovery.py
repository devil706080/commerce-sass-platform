from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from redis.exceptions import RedisError

from identity_access.api.dependencies import require_storefront_tenant
from identity_access.config.settings import Settings, discovery_settings
from identity_access.repositories.postgres import IdentityRepository
from identity_access.services.discovery import Limited, limit_lookups

router = APIRouter(prefix="/api/v1/customers/discovery")
Store = Annotated[Settings, Depends(require_storefront_tenant)]


class Email(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(max_length=254, pattern=r"^[a-zA-Z0-9._%+'-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
    browser: UUID


@router.post("")
def discover(body: Email, settings: Store, response: Response):
    response.headers["Cache-Control"] = "no-store"
    email = body.email.lower()
    try:
        limit_lookups(discovery_settings(), settings.tenant_id, body.browser)
        method = IdentityRepository(settings).sign_in_method(email)
        if method == "google" and not settings.google_enabled:
            method = "unavailable"
        return {"method": method}
    except Limited:
        raise HTTPException(429, "Too many sign-in attempts") from None
    except (RedisError, OSError, ValueError, KeyError, psycopg.Error):
        raise HTTPException(503, "Sign-in unavailable") from None
