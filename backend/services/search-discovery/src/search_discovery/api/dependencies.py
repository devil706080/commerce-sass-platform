import jwt
from fastapi import Header, HTTPException

from search_discovery.config.settings import signing_key
from search_discovery.core.security import Tenant, verify_context


def storefront(context: str = Header("", alias="X-Tenant-Context")) -> Tenant:
    try:
        key = signing_key()
    except KeyError:
        raise HTTPException(503, "Search unavailable") from None
    try:
        return verify_context(context, key)
    except (jwt.PyJWTError, KeyError, AttributeError, TypeError, ValueError):
        raise HTTPException(403, "Invalid tenant context") from None
