from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from pricing_promotions.config.settings import Settings

bearer = HTTPBearer(auto_error=False, bearerFormat="JWT")


@dataclass(frozen=True)
class AdminPrincipal:
    subject: str


def require_admin(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> AdminPrincipal:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    settings: Settings = request.app.state.settings
    if not all((settings.oidc_issuer, settings.oidc_audience, settings.oidc_jwks_url)):
        raise HTTPException(status_code=503, detail="Administrator authentication unavailable")
    try:
        key = request.app.state.jwks_client.get_signing_key_from_jwt(credentials.credentials)
        claims = jwt.decode(
            credentials.credentials,
            key.key,
            algorithms=["RS256"],
            audience=settings.oidc_audience,
            issuer=settings.oidc_issuer,
            options={"require": ["exp", "iat", "sub"]},
        )
        roles = claims.get("realm_access", {}).get("roles", [])
        if "tenant-admin" not in roles:
            raise HTTPException(status_code=403, detail="Tenant Admin role required")
        return AdminPrincipal(subject=str(claims["sub"]))
    except HTTPException:
        raise
    except jwt.PyJWTError, OSError, TypeError, ValueError:
        raise HTTPException(status_code=401, detail="Invalid access token") from None
