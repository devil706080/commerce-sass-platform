import hashlib
import json
import secrets
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

import jwt
from fastapi import Header, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient


bearer = HTTPBearer(auto_error=False, bearerFormat="JWT")


@dataclass(frozen=True)
class Principal:
    subject: str | None


def new_guest_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def request_hash(payload: object) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def request_context(
    request: Request,
    tenant_context: str | None = Header(None, alias="X-Tenant-Context"),
    credentials: HTTPAuthorizationCredentials | None = Security(bearer),
) -> Principal:
    settings = request.app.state.settings
    if not tenant_context or not settings.tenant_context_signing_secret:
        raise HTTPException(status_code=404, detail="Tenant context not found")
    try:
        claims = jwt.decode(tenant_context, settings.tenant_context_signing_secret, algorithms=["HS256"], audience="cart-api", issuer="platform-control-plane", options={"require": ["exp", "iat", "tenant_id", "hostname", "database_name", "schema_name", "runtime_role", "secret_reference"]})
        reference = str(claims["secret_reference"])
        if claims.get("channel") != "storefront":
            raise HTTPException(status_code=403, detail="Storefront context required")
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
        return Principal(str(identity["sub"]))
    except HTTPException:
        raise
    except (jwt.PyJWTError, OSError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid access token") from None
