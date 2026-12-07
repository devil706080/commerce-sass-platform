import hmac
from uuid import UUID

import jwt

from orders.config.settings import checkout_token, tenant_signing_key


class SecurityError(Exception):
    pass


class AuthorizationUnavailable(SecurityError):
    pass


def verify_checkout(context: str, credential: str) -> tuple[dict, str]:
    service_token = checkout_token()
    signing_key = tenant_signing_key()
    if not service_token or not signing_key:
        raise AuthorizationUnavailable("Orders authorization unavailable")
    if not hmac.compare_digest(service_token.encode(), credential.encode()):
        raise SecurityError("Checkout service required")
    return verify_tenant(context, "checkout")


def verify_tenant(context: str, channel: str) -> tuple[dict, str]:
    signing_key = tenant_signing_key()
    if not signing_key:
        raise AuthorizationUnavailable("Orders authorization unavailable")
    try:
        claims = jwt.decode(
            context, signing_key, algorithms=["HS256"], issuer="platform-control-plane",
            audience="orders-api", options={"require": [
                "exp", "iat", "tenant_id", "database_name", "schema_name",
                "runtime_role", "secret_reference", "channel",
            ]},
        )
        tenant = str(UUID(claims["tenant_id"]))
        if claims["channel"] != channel:
            raise ValueError("Invalid channel")
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
        raise SecurityError("Orders tenant context unavailable") from None
    return claims, tenant
