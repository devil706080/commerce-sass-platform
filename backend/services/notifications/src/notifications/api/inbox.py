from typing import Annotated, Literal
from uuid import UUID

import httpx
import jwt
import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response

from notifications.api.routes import capacity
from notifications.config.settings import required
from notifications.core.security import verify_context
from notifications.repositories import inbox
from notifications.repositories.database import connect

router = APIRouter(prefix="/api/v1/inbox/{channel}")


def mailbox(
    channel: Literal["storefront", "tenant_admin"],
    response: Response,
    authorization: Annotated[str | None, Header()] = None,
    context: Annotated[str | None, Header(alias="X-Tenant-Context")] = None,
    identity: Annotated[str | None, Header(alias="X-Identity-Context")] = None,
):
    response.headers["Cache-Control"] = "private, no-store"
    if not authorization or not authorization.startswith("Bearer ") or len(authorization) > 8192:
        raise HTTPException(401, "Sign in required")
    if not identity:
        raise HTTPException(403, "Membership required")
    try:
        tenant = verify_context(
            context or "", required("TENANT_CONTEXT_SIGNING_SECRET", 32), channel=channel
        )
    except jwt.InvalidTokenError, ValueError, TypeError, AttributeError:
        raise HTTPException(403, "Invalid notification context") from None
    staff = channel == "tenant_admin"
    path = "/api/v1/me" if staff else "/api/v1/customers/me"
    try:
        result = httpx.get(
            required("IDENTITY_API_INTERNAL_URL").rstrip("/") + path,
            headers={"Authorization": authorization, "X-Tenant-Context": identity},
            timeout=4,
            follow_redirects=False,
            trust_env=False,
        )
        if result.status_code in (401, 403, 404):
            raise HTTPException(401 if result.status_code == 401 else 403, "Access denied")
        data = result.raise_for_status().json()
        if UUID(data["tenant_id"]) != tenant.id:
            raise HTTPException(403, "Tenant mismatch")
        if staff:
            member = data["membership"]
            if member["status"] != "ACTIVE" or member["role"] not in {
                "TENANT_ADMIN",
                "TENANT_OWNER",
            }:
                raise HTTPException(403, "Access denied")
            recipient = UUID(member["principal_id"])
        else:
            recipient = UUID(data["customer_id"])
    except httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError:
        raise HTTPException(503, "Membership unavailable") from None
    if not capacity.acquire(blocking=False):
        raise HTTPException(503, "Inbox busy")
    try:
        with connect(tenant) as db:
            yield db, {"recipient": recipient, "audience": "staff" if staff else "customer"}
    except LookupError:
        raise HTTPException(404, "Notification unavailable") from None
    except psycopg.Error, OSError, ValueError:
        raise HTTPException(503, "Inbox unavailable") from None
    finally:
        capacity.release()


Mailbox = Annotated[tuple, Depends(mailbox, scope="function")]


@router.get("")
def history(
    access: Mailbox, cursor: UUID | None = None, limit: Annotated[int, Query(ge=1, le=25)] = 10
):
    return inbox.page(*access, cursor, limit)


@router.get("/unread")
def unread(access: Mailbox):
    return {"unread": inbox.unread_count(*access)}


@router.post("/read")
def read(access: Mailbox, event_id: UUID):
    return inbox.mark_read(*access, event_id)


@router.post("/read-all")
def read_all(access: Mailbox):
    return inbox.mark_read(*access, None)
