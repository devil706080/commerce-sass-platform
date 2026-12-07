import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

import httpx
import jwt
from fastapi import Header, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient


bearer = HTTPBearer(auto_error=False, bearerFormat="JWT")


@dataclass(frozen=True)
class Principal:
    subject: str | None


def _resolve_tenant(request: Request, tenant_context: str | None, channel: str) -> None:
    settings = request.app.state.settings
    if not tenant_context or not settings.tenant_context_signing_secret:
        raise HTTPException(status_code=404, detail="Tenant context not found")
    try:
        claims = jwt.decode(tenant_context, settings.tenant_context_signing_secret, algorithms=["HS256"], audience="cart-api", issuer="platform-control-plane", options={"require": ["exp", "iat", "tenant_id", "hostname", "database_name", "schema_name", "runtime_role", "secret_reference"]})
        reference = str(claims["secret_reference"])
        if claims.get("channel") != channel:
            raise HTTPException(status_code=403, detail="Invalid cart channel")
        filename = reference.removeprefix("local-volume://")
        if not reference.startswith("local-volume://") or Path(filename).name != filename:
            raise ValueError("invalid secret reference")
        secret = json.loads((settings.provisioned_secrets_dir / filename).read_text(encoding="utf-8"))
        database_url = "postgresql://{}:{}@{}:{}/{}".format(quote_plus(str(claims["runtime_role"])), quote_plus(secret["runtime_password"]), settings.db_host, settings.db_port, claims["database_name"])
        request.state.tenant_settings = settings.with_database(database_url, str(claims["schema_name"]))
        request.state.tenant_id = str(claims["tenant_id"])
        request.state.tenant_hostname = str(claims["hostname"])
    except (jwt.PyJWTError, KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=401, detail="Invalid tenant context") from None


def checkout_context(request: Request, tenant_context: str | None = Header(None, alias="X-Tenant-Context")) -> None:
    _resolve_tenant(request, tenant_context, "checkout")


def request_context(
    request: Request,
    tenant_context: str | None = Header(None, alias="X-Tenant-Context"),
    credentials: HTTPAuthorizationCredentials | None = Security(bearer),
) -> Principal:
    _resolve_tenant(request, tenant_context, "storefront")
    settings = request.app.state.settings
    if credentials is None:
        return Principal(None)
    if not all((settings.oidc_issuer, settings.oidc_audience, settings.oidc_jwks_url)):
        raise HTTPException(status_code=503, detail="Customer authentication unavailable")
    try:
        key = PyJWKClient(settings.oidc_jwks_url, timeout=3).get_signing_key_from_jwt(credentials.credentials)
        identity = jwt.decode(credentials.credentials, key.key, algorithms=["RS256"], audience=settings.oidc_audience, issuer=settings.oidc_issuer, options={"require": ["exp", "iat", "sub"]})
        roles = identity.get("realm_access", {}).get("roles", [])
        if "customer" not in roles:
            raise HTTPException(status_code=403, detail="Customer role required")
        subject = str(identity["sub"])
        require_customer_membership(request, credentials.credentials, subject)
        return Principal(subject)
    except HTTPException:
        raise
    except (jwt.PyJWTError, OSError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid access token") from None

def require_customer_membership(request: Request, token: str, subject: str) -> None:
    settings = request.app.state.settings
    if not all((settings.identity_url, settings.control_plane_url, settings.broker_token)):
        raise HTTPException(503, "Customer membership verification unavailable")
    try:
        with httpx.Client(timeout=5) as client:
            context = client.post(
                f"{settings.control_plane_url}/_internal/tenant-context",
                params={"service_key": "identity_access", "channel": "storefront"},
                headers={"Authorization": f"Bearer {settings.broker_token}",
                         "X-Forwarded-Host": request.state.tenant_hostname},
            )
            context.raise_for_status()
            membership = client.get(
                f"{settings.identity_url}/api/v1/customers/me",
                headers={"Authorization": f"Bearer {token}",
                         "X-Tenant-Context": context.json()["token"]},
            )
            if membership.status_code in (401, 403):
                raise HTTPException(403, "This account is not registered with this store")
            membership.raise_for_status()
            record = membership.json()
            if record.get("tenant_id") != request.state.tenant_id or record.get("subject") != subject:
                raise HTTPException(403, "This account is not registered with this store")
    except (httpx.HTTPError, KeyError, ValueError, AttributeError):
        raise HTTPException(503, "Customer membership verification unavailable") from None
