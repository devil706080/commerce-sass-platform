import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote_plus

import jwt
from fastapi import Depends, Header, HTTPException, Request

from catalogue.config.settings import Settings
from catalogue.dependencies.auth import CatalogueIdentity, require_catalogue_admin

ContextChannel = Literal["tenant_admin", "storefront"]
POSTGRES_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
HOSTNAME = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$"
)


def _validated_identifier(claims: dict[str, object], name: str) -> str:
    value = claims.get(name)
    if not isinstance(value, str) or POSTGRES_IDENTIFIER.fullmatch(value) is None:
        raise ValueError(f"invalid {name}")
    return value


def _tenant_settings(
    request: Request,
    tenant_context: str | None,
    expected_channel: ContextChannel,
) -> Settings:
    settings: Settings = request.app.state.settings
    if not tenant_context or not settings.tenant_context_signing_secret:
        raise HTTPException(status_code=404, detail="Tenant context not found")
    try:
        claims = jwt.decode(
            tenant_context,
            settings.tenant_context_signing_secret,
            algorithms=["HS256"],
            audience="catalogue-api",
            issuer="platform-control-plane",
            options={
                "require": [
                    "exp",
                    "iat",
                    "iss",
                    "aud",
                    "tenant_id",
                    "hostname",
                    "database_name",
                    "schema_name",
                    "runtime_role",
                    "secret_reference",
                    "channel",
                ]
            },
        )
        if claims["channel"] != expected_channel:
            raise ValueError("invalid tenant context channel")
        hostname = claims["hostname"]
        if (
            not isinstance(hostname, str)
            or hostname != hostname.lower().rstrip(".")
            or HOSTNAME.fullmatch(hostname) is None
        ):
            raise ValueError("invalid hostname")
        database_name = _validated_identifier(claims, "database_name")
        schema_name = _validated_identifier(claims, "schema_name")
        runtime_role = _validated_identifier(claims, "runtime_role")
        reference = claims["secret_reference"]
        if not isinstance(reference, str):
            raise TypeError("invalid secret reference")
        filename = reference.removeprefix("local-volume://")
        if (
            not reference.startswith("local-volume://")
            or not filename
            or Path(filename).name != filename
        ):
            raise ValueError("invalid secret reference")
        payload = json.loads(
            (settings.provisioned_secrets_dir / filename).read_text(encoding="utf-8")
        )
        runtime_password = payload.get("runtime_password")
        if not isinstance(runtime_password, str) or not runtime_password:
            raise ValueError("invalid runtime credential")
        database_url = (
            f"postgresql://{quote_plus(runtime_role)}:{quote_plus(runtime_password)}"
            f"@{settings.db_host}:{settings.db_port}/{database_name}"
        )
        tenant_id = claims["tenant_id"]
        if not isinstance(tenant_id, str) or not tenant_id:
            raise ValueError("invalid tenant id")
        request.state.tenant_id = tenant_id
        request.state.tenant_hostname = hostname
        return replace(settings, database_url=database_url, schema_name=schema_name)
    except (
        jwt.PyJWTError,
        KeyError,
        OSError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
    ):
        raise HTTPException(status_code=401, detail="Invalid tenant context") from None


def admin_context(
    request: Request,
    identity: Annotated[CatalogueIdentity, Depends(require_catalogue_admin)],
    tenant_context: str | None = Header(None, alias="X-Tenant-Context"),
) -> CatalogueIdentity:
    request.state.tenant_settings = _tenant_settings(
        request, tenant_context, expected_channel="tenant_admin"
    )
    return identity


def storefront_context(
    request: Request,
    tenant_context: str | None = Header(None, alias="X-Tenant-Context"),
) -> None:
    request.state.tenant_settings = _tenant_settings(
        request, tenant_context, expected_channel="storefront"
    )
