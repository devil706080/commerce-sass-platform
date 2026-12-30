import hmac
import os
import json
from pathlib import Path
from urllib.parse import quote_plus

import jwt
from fastapi import Depends, Header, HTTPException, Request

from inventory.core.security import InventoryIdentity, require_inventory_staff
from inventory.config.settings import Settings


def inventory_context(
    request: Request,
    tenant_context: str | None = Header(None, alias="X-Tenant-Context"),
    identity: InventoryIdentity = Depends(require_inventory_staff),
) -> InventoryIdentity:
    _resolve_context(request, tenant_context, "inventory-api", "tenant_admin")
    return identity


def availability_context(
    request: Request,
    tenant_context: str | None = Header(None, alias="X-Tenant-Context"),
) -> None:
    _resolve_context(request, tenant_context, "inventory-availability-api", "storefront")


def checkout_reservation_context(
    request: Request,
    tenant_context: str | None = Header(None, alias="X-Tenant-Context"),
) -> None:
    _resolve_context(request, tenant_context, "inventory-reservations-api", "checkout")


def _resolve_context(
    request: Request, tenant_context: str | None, audience: str, channel: str
) -> None:
    settings: Settings = request.app.state.settings
    if not tenant_context or not settings.tenant_context_signing_secret:
        raise HTTPException(status_code=404, detail="Tenant context not found")
    try:
        claims = jwt.decode(
            tenant_context,
            settings.tenant_context_signing_secret,
            algorithms=["HS256"],
            audience=audience,
            issuer="platform-control-plane",
            options={"require": ["exp", "iat", "iss", "aud", "tenant_id", "hostname", "database_name", "schema_name", "runtime_role", "secret_reference"]},
        )
        if claims.get("channel") != channel:
            raise HTTPException(status_code=403, detail="Tenant channel is not authorized")
        reference = str(claims["secret_reference"])
        filename = reference.removeprefix("local-volume://")
        if not reference.startswith("local-volume://") or not filename or Path(filename).name != filename:
            raise ValueError("invalid secret reference")
        secret = json.loads((settings.provisioned_secrets_dir / filename).read_text(encoding="utf-8"))
        database_url = "postgresql://{}:{}@{}:{}/{}".format(
            quote_plus(str(claims["runtime_role"])), quote_plus(secret["runtime_password"]),
            settings.db_host, settings.db_port, claims["database_name"],
        )
        request.state.tenant_settings = settings.with_database(database_url, str(claims["schema_name"]))
        request.state.tenant_id = str(claims["tenant_id"])
    except (jwt.PyJWTError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=401, detail="Invalid tenant context") from None


def cancellation_context(
    request: Request,
    tenant_id: str,
    tenant_context: str = Header("", alias="X-Tenant-Context"),
    credential: str = Header("", alias="X-Cancellation-Token"),
    channel: str = Header("", alias="X-Order-Channel"),
) -> None:
    expected = os.getenv("INVENTORY_CANCELLATION_TOKEN")
    if not expected or not hmac.compare_digest(expected.encode(), credential.encode()):
        raise HTTPException(403, "Orders service required")
    audiences = {"tenant_admin": "inventory-api", "checkout": "inventory-reservations-api"}
    if channel not in audiences:
        raise HTTPException(403, "Invalid order channel")
    _resolve_context(request, tenant_context, audiences[channel], channel)
    if request.state.tenant_id != tenant_id:
        raise HTTPException(403, "Order tenant mismatch")


def return_context(
    request: Request, tenant_id: str,
    tenant_context: str = Header("", alias="X-Tenant-Context"),
    credential: str = Header("", alias="X-Returns-Token"),
):
    expected = os.getenv("INVENTORY_RETURNS_TOKEN")
    if not expected or not hmac.compare_digest(expected.encode(), credential.encode()):
        raise HTTPException(403, "Orders service required")
    _resolve_context(request, tenant_context, "inventory-api", "tenant_admin")
    if request.state.tenant_id != tenant_id:
        raise HTTPException(403, "Order tenant mismatch")
