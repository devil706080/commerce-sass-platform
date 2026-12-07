from typing import Annotated

import httpx
import jwt
from fastapi import Depends, Header, HTTPException, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from checkout_orchestrator.config.settings import Settings, settings
from checkout_orchestrator.core.security import checkout_tenant, customer_subject
from checkout_orchestrator.domain import CheckoutConflict
from checkout_orchestrator.services.pricing import PriceGateway


Config = Annotated[Settings, Depends(settings)]
bearer = HTTPBearer(auto_error=False)


def access(
    config: Config,
    credential: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
    tenant_context: Annotated[str, Header(alias="X-Tenant-Context")] = "",
):
    if credential is None:
        raise HTTPException(401, "Customer sign-in required")
    try:
        tenant = checkout_tenant(tenant_context, config)
        subject = customer_subject(credential.credentials, config)
        if config.identity_api_internal_url is None:
            raise HTTPException(503, "Customer membership verification unavailable")
        with httpx.Client(timeout=5) as client:
            gateway = PriceGateway(client, config, tenant, credential.credentials)
            token = gateway.context("identity_access", "identity-storefront-api")
            response = client.get(
                f"{str(config.identity_api_internal_url).rstrip('/')}/api/v1/customers/me",
                headers={"X-Tenant-Context": token, "Authorization": f"Bearer {credential.credentials}"},
            )
            if response.status_code in (401, 403):
                raise HTTPException(403, "This account is not registered with this store")
            response.raise_for_status()
            member = response.json()
            if member.get("subject") != subject or member.get("tenant_id") != str(tenant.id):
                raise HTTPException(403, "This account is not registered with this store")
        return tenant, subject, credential.credentials
    except (httpx.HTTPError, CheckoutConflict, KeyError):
        raise HTTPException(503, "Customer membership verification unavailable") from None
    except PermissionError as error:
        raise HTTPException(403, str(error)) from None
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
        raise HTTPException(401, "Invalid checkout authorization") from None
