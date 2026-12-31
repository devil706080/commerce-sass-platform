import hmac
from threading import BoundedSemaphore
from typing import Annotated

import jwt
import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import Field

from notifications.config.settings import number, required
from notifications.core.security import Tenant, verify_context
from notifications.domain import Event
from notifications.repositories.database import connect
from notifications.repositories.messages import Conflict, enqueue

router = APIRouter()
capacity = BoundedSemaphore(number("NOTIFICATIONS_WRITERS", 12, 16))


def producer(
    authorization: Annotated[str | None, Header()] = None,
    context: Annotated[str | None, Header(alias="X-Tenant-Context")] = None,
):
    expected = "Bearer " + required("NOTIFICATIONS_ORDERS_TOKEN", 32)
    if not hmac.compare_digest((authorization or "").encode(), expected.encode()):
        raise HTTPException(401, "Producer authentication required")
    try:
        return verify_context(context or "", required("TENANT_CONTEXT_SIGNING_SECRET", 32))
    except jwt.InvalidTokenError, ValueError, TypeError, AttributeError:
        raise HTTPException(403, "Invalid notification context") from None


@router.get("/health")
def health():
    return {"status": "ok"}


@router.post("/_internal/v1/events", status_code=202)
def accept(
    event: Event | Annotated[list[Event], Field(min_length=1, max_length=100)],
    tenant: Annotated[Tenant, Depends(producer)],
):
    events = event if isinstance(event, list) else [event]
    if any(item.tenant_id != tenant.id for item in events):
        raise HTTPException(403, "Tenant mismatch")
    if not capacity.acquire(blocking=False):
        raise HTTPException(503, "Retry notification later", headers={"Retry-After": "2"})
    try:
        with connect(tenant) as db:
            created = sum(enqueue(db, item) for item in events)
    except Conflict:
        raise HTTPException(409, "Event identifier conflict") from None
    except psycopg.Error, OSError, KeyError, ValueError:
        raise HTTPException(503, "Notification storage unavailable") from None
    finally:
        capacity.release()
    return {"accepted": True, "duplicate": not created}
