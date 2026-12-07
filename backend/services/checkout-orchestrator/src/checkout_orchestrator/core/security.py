from dataclasses import dataclass
from functools import lru_cache
from uuid import UUID

import jwt

from checkout_orchestrator.config.settings import Settings


@dataclass(frozen=True)
class Tenant:
    id: UUID
    hostname: str
    database: str
    schema: str
    role: str
    secret_reference: str


def verify_tenant(token: str, config: Settings, audience: str, channel: str) -> dict:
    claims = jwt.decode(
        token, config.tenant_context_signing_secret.get_secret_value(), algorithms=["HS256"],
        issuer="platform-control-plane", audience=audience, options={"require": [
            "exp", "iat", "tenant_id", "hostname", "database_name", "schema_name",
            "runtime_role", "secret_reference", "channel",
        ]},
    )
    if claims["channel"] != channel:
        raise jwt.InvalidTokenError("Incorrect tenant channel")
    return claims


def checkout_tenant(token: str, config: Settings) -> Tenant:
    claims = verify_tenant(token, config, "checkout-api", "storefront")
    return Tenant(UUID(claims["tenant_id"]), claims["hostname"], claims["database_name"],
                  claims["schema_name"], claims["runtime_role"], claims["secret_reference"])


@lru_cache(maxsize=4)
def jwks(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, timeout=3)


def customer_subject(token: str, config: Settings) -> str:
    key = jwks(str(config.checkout_oidc_jwks_url)).get_signing_key_from_jwt(token)
    claims = jwt.decode(token, key.key, algorithms=["RS256"], issuer=config.checkout_oidc_issuer,
                        audience=config.checkout_oidc_audience,
                        options={"require": ["exp", "iat", "sub"]})
    if "customer" not in claims.get("realm_access", {}).get("roles", []):
        raise PermissionError("Customer role required")
    subject = claims["sub"]
    if not 1 <= len(subject) <= 255:
        raise jwt.InvalidTokenError("Invalid customer subject")
    return subject
