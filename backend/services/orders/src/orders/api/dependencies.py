from typing import Annotated

from fastapi import Header, HTTPException

from orders.core.security import AuthorizationUnavailable, SecurityError, verify_checkout
from orders.repositories.postgres import tenant_database


def authorize(
    context: Annotated[str, Header(alias="X-Tenant-Context")] = "",
    credential: Annotated[str, Header(alias="X-Orders-Checkout-Token")] = "",
):
    try:
        claims, tenant = verify_checkout(context, credential)
        return tenant_database(claims), claims["schema_name"], tenant
    except AuthorizationUnavailable as error:
        raise HTTPException(503, str(error)) from None
    except SecurityError as error:
        raise HTTPException(403, str(error)) from None
    except (OSError, KeyError, AttributeError, ValueError, TypeError):
        raise HTTPException(403, "Orders tenant context unavailable") from None
