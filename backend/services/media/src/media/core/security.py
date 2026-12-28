import json
from dataclasses import dataclass, replace
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from psycopg.conninfo import make_conninfo

bearer_scheme = HTTPBearer(bearerFormat="JWT")


@dataclass(frozen=True)
class Identity:
    subject: str
    roles: tuple[str, ...]


def require_media_identity(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials, Security(bearer_scheme)],
) -> Identity:
    settings = request.app.state.settings
    if not all((settings.issuer, settings.audience, settings.jwks_url)):
        raise HTTPException(503, "Media authentication is unavailable")
    try:
        claims = jwt.decode(
            credentials.credentials,
            PyJWKClient(settings.jwks_url, timeout=3)
            .get_signing_key_from_jwt(credentials.credentials)
            .key,
            algorithms=["RS256"],
            audience=settings.audience,
            issuer=settings.issuer,
            options={"require": ["exp", "iat", "sub"]},
        )
    except (jwt.PyJWTError, OSError, ValueError):
        raise HTTPException(401, "Invalid access token") from None
    realm = claims.get("realm_access")
    roles = realm.get("roles") if isinstance(realm, dict) else None
    subject = claims.get("sub")
    if (
        not isinstance(subject, str) or not subject.strip()
        or not isinstance(roles, list)
        or not any(role in roles for role in ("tenant-admin", "platform-operator"))
    ):
        raise HTTPException(403, "Tenant authorization unavailable")
    return Identity(subject, tuple(str(role) for role in roles))


def require_tenant_context(
    request: Request,
    tenant_context: str | None = Header(None, alias="X-Tenant-Context"),
) -> None:
    settings = request.app.state.settings
    if not tenant_context or not settings.tenant_context_signing_secret:
        raise HTTPException(404, "Tenant context not found")
    try:
        context = jwt.decode(
            tenant_context,
            settings.tenant_context_signing_secret,
            algorithms=["HS256"],
            audience="media-api",
            issuer="platform-control-plane",
            options={
                "require": [
                    "exp",
                    "iat",
                    "iss",
                    "aud",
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
        channel = context["channel"]
        if channel not in {"tenant_admin", "storefront"}:
            raise ValueError("invalid tenant channel")
        tenant = UUID(str(context["tenant_id"]))
        database = f"t_{tenant.hex}"
        role = f"{database}_{settings.schema}_rt"
        reference = str(context["secret_reference"])
        secret_id = UUID(reference.removeprefix("local-volume://").removesuffix(".json"))
        filename = f"{secret_id}.json"
        if (
            reference != f"local-volume://{filename}"
            or context["database_name"] != database
            or context["runtime_role"] != role
            or context["schema_name"] != settings.schema
            or not isinstance(context["hostname"], str)
            or not context["hostname"].strip()
        ):
            raise ValueError("Invalid media binding")
        secret = settings.provisioned_secrets_dir / filename
        if secret.is_symlink():
            raise ValueError("Invalid credential path")
        password = json.loads(secret.read_text(encoding="utf-8"))["runtime_password"]
        if not isinstance(password, str) or not password:
            raise ValueError("Missing media credential")
        database_url = make_conninfo(
            user=role, password=password, host=settings.db_host, port=settings.db_port,
            dbname=database, connect_timeout=3,
        )
        root = settings.storage_root.resolve() / str(tenant)
        if root.is_symlink() or root.resolve() != root:
            raise ValueError("Invalid media directory")
        request.state.tenant_settings = replace(
            settings,
            database_url=database_url,
            storage_root=root,
        )
        request.state.prescription_requested = context.get("prescription_requested") is True
        request.state.prescription_management = context.get("prescription_management") is True
        request.state.tenant_channel = channel
        request.state.tenant_id = tenant
        request.state.tenant_hostname = context["hostname"]
    except (
        jwt.PyJWTError,
        KeyError,
        OSError,
        TypeError,
        ValueError,
    ):
        raise HTTPException(401, "Invalid tenant context") from None


def require_tenant_admin(
    request: Request,
    identity: Annotated[Identity, Depends(require_media_identity)],
    _context: Annotated[None, Depends(require_tenant_context)],
) -> Identity:
    if request.state.tenant_channel != "tenant_admin":
        raise HTTPException(403, "Tenant Admin context required")
    return identity


def require_storefront_context(
    request: Request,
    _context: Annotated[None, Depends(require_tenant_context)],
) -> None:
    if request.state.tenant_channel != "storefront":
        raise HTTPException(403, "Storefront context required")
