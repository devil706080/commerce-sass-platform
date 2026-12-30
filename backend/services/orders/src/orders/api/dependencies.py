from typing import Annotated
import os

import httpx
from fastapi import Header, HTTPException, Request

from orders.core.security import AuthorizationUnavailable, SecurityError, verify_checkout, verify_tenant
from orders.repositories.postgres import tenant_database


def authorize(
    request: Request,
    context: Annotated[str, Header(alias="X-Tenant-Context")] = "",
    credential: Annotated[str, Header(alias="X-Orders-Checkout-Token")] = "",
):
    try:
        claims, tenant = verify_checkout(context, credential)
        request.state.order_host = claims.get("hostname")
        return tenant_database(claims), claims["schema_name"], tenant
    except AuthorizationUnavailable as error:
        raise HTTPException(503, str(error)) from None
    except SecurityError as error:
        raise HTTPException(403, str(error)) from None
    except (OSError, KeyError, AttributeError, ValueError, TypeError):
        raise HTTPException(403, "Orders tenant context unavailable") from None


def authorize_staff(
    request: Request,
    context: Annotated[str, Header(alias="X-Tenant-Context")] = "",
    authorization: Annotated[str, Header()] = "",
):
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Staff sign-in required")
    control = os.getenv("CONTROL_PLANE_INTERNAL_URL")
    identity = os.getenv("IDENTITY_API_INTERNAL_URL")
    broker = os.getenv("TENANT_CONTEXT_BROKER_TOKEN")
    if not all((control, identity, broker)):
        raise HTTPException(503, "Staff authorization unavailable")
    try:
        claims, tenant = verify_tenant(context, "tenant_admin")
        with httpx.Client(timeout=3) as client:
            issued = client.post(f"{control}/_internal/tenant-context",
                                 params={"service_key": "identity_access", "channel": "tenant_admin"},
                                 headers={"Authorization": f"Bearer {broker}", "X-Forwarded-Host": claims["hostname"]})
            issued.raise_for_status()
            response = client.get(f"{identity}/api/v1/me",
                                  headers={"Authorization": authorization, "X-Tenant-Context": issued.json()["token"]})
            if response.status_code in (401, 403, 404):
                raise HTTPException(403, "Orders access denied")
            response.raise_for_status()
        result = response.json()
        membership = result["membership"]
        if (result["tenant_id"] != tenant or membership["status"] != "ACTIVE"
                or membership["role"] not in {"TENANT_OWNER", "TENANT_ADMIN"}):
            raise HTTPException(403, "Orders access denied")
        request.state.staff_id = membership.get("principal_id")
        request.state.order_host = claims.get("hostname")
        return tenant_database(claims), claims["schema_name"], tenant
    except AuthorizationUnavailable:
        raise HTTPException(503, "Staff authorization unavailable") from None
    except SecurityError:
        raise HTTPException(403, "Orders access denied") from None
    except (httpx.HTTPError, OSError, KeyError, ValueError, TypeError):
        raise HTTPException(503, "Staff authorization unavailable") from None
