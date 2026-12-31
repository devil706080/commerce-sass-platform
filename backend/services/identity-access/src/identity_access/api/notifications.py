import hmac
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Header, HTTPException
from pydantic import StringConstraints

from identity_access.api.dependencies import require_storefront_tenant
from identity_access.config.settings import Settings
from identity_access.repositories.postgres import IdentityRepository

router = APIRouter(prefix="/_internal/v1", include_in_schema=False)
Subject = Annotated[str, StringConstraints(min_length=1, max_length=255)]


@router.post("/notification-recipients")
def recipients(
    subjects: Annotated[list[Subject], Body(min_length=1, max_length=100)],
    settings: Annotated[Settings, Depends(require_storefront_tenant)],
    authorization: Annotated[str, Header()] = "",
):
    token = settings.notification_lookup_token
    if len(token) < 32 or not hmac.compare_digest(authorization.encode(), ("Bearer " + token).encode()):
        raise HTTPException(403, "Internal authorization required")
    return IdentityRepository(settings).notification_recipients(subjects)
