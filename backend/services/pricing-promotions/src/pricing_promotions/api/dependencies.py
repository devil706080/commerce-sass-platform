import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

import jwt
from fastapi import Header, HTTPException, Request

from pricing_promotions.config.settings import Settings


@dataclass(frozen=True)
class TenantRequestContext:
    settings: Settings
    tenant_id: str
    hostname: str
    channel: str


def _tenant_context(request: Request, token: str | None) -> TenantRequestContext:
    settings: Settings = request.app.state.settings
    if not token or not settings.tenant_context_signing_secret:
        raise HTTPException(status_code=404, detail="Tenant context not found")
    try:
        claims = jwt.decode(
            token,
            settings.tenant_context_signing_secret,
            algorithms=["HS256"],
            audience="pricing-api",
            issuer="platform-control-plane",
            options={
                "require": [
                    "exp",
                    "iat",
                    "tenant_id",
                    "hostname",
                    "channel",
                    "database_name",
                    "schema_name",
                    "runtime_role",
                    "secret_reference",
                ]
            },
        )
        reference = str(claims["secret_reference"])
        filename = reference.removeprefix("local-volume://")
        if not reference.startswith("local-volume://") or Path(filename).name != filename:
            raise ValueError("invalid secret reference")
        secret = json.loads(
            (settings.provisioned_secrets_dir / filename).read_text(encoding="utf-8")
        )
        database_url = "postgresql://{}:{}@{}:{}/{}".format(
            quote_plus(str(claims["runtime_role"])),
            quote_plus(secret["runtime_password"]),
            settings.db_host,
            settings.db_port,
            claims["database_name"],
        )
        return TenantRequestContext(
            settings=settings.with_database(database_url, str(claims["schema_name"])),
            tenant_id=str(claims["tenant_id"]),
            hostname=str(claims["hostname"]),
            channel=str(claims["channel"]),
        )
    except jwt.PyJWTError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError:
        raise HTTPException(status_code=401, detail="Invalid tenant context") from None


def require_admin_context(
    request: Request,
    tenant_context: str | None = Header(None, alias="X-Tenant-Context"),
) -> TenantRequestContext:
    context = _tenant_context(request, tenant_context)
    if context.channel != "tenant_admin":
        raise HTTPException(status_code=403, detail="Tenant Admin context required")
    return context


def require_storefront_context(
    request: Request,
    tenant_context: str | None = Header(None, alias="X-Tenant-Context"),
) -> TenantRequestContext:
    context = _tenant_context(request, tenant_context)
    if context.channel != "storefront":
        raise HTTPException(status_code=403, detail="Storefront context required")
    return context
