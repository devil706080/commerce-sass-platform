import json
from uuid import UUID
from typing import Annotated
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request as IdentityRequest, build_opener

import jwt
from fastapi import Depends, Header, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials

from media.core.security import bearer_scheme, require_tenant_context


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def membership(url: str, context: str, access_token: str, tenant: str) -> dict:
    request = IdentityRequest(
        url,
        headers={"Authorization": f"Bearer {access_token}", "X-Tenant-Context": context},
    )
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=3) as response:
            member = json.loads(response.read(8192))
    except HTTPError as error:
        if error.code in (401, 403, 404):
            raise HTTPException(403, "Customer membership required") from None
        raise HTTPException(503, "Membership verification unavailable") from None
    except (OSError, ValueError):
        raise HTTPException(503, "Membership verification unavailable") from None
    if not isinstance(member, dict) or member.get("tenant_id") != tenant:
        raise HTTPException(403, "Tenant membership required")
    return member


def customer_subject(url: str, context: str, access_token: str, tenant: str) -> str:
    member = membership(f"{url}/api/v1/customers/me", context, access_token, tenant)
    subject = member.get("subject")
    if not isinstance(subject, str) or not subject.strip():
        raise HTTPException(403, "Customer membership required")
    return subject


def document_context(
    request: Request,
    _: Annotated[None, Depends(require_tenant_context)],
    credentials: Annotated[HTTPAuthorizationCredentials, Security(bearer_scheme)],
    identity_context: Annotated[str, Header(alias="X-Identity-Context", max_length=8192)],
) -> str:
    settings = request.state.tenant_settings
    tenant = str(request.state.tenant_id)
    if len(credentials.credentials) > 8192:
        raise HTTPException(401, "Invalid access token")
    if settings.sample_tenant:
        enabled = (
            not settings.private_documents
            and settings.sample_tenant == tenant
            and request.state.prescription_requested
            and request.state.tenant_hostname.endswith(".localhost")
        )
    else:
        enabled = settings.private_documents and request.state.prescription_management
    if not enabled or not settings.identity_url or not settings.issuer:
        raise HTTPException(404, "Documents unavailable")
    channel = request.state.tenant_channel
    audience = "identity-api" if channel == "tenant_admin" else "identity-storefront-api"
    try:
        claims = jwt.decode(
            identity_context, settings.tenant_context_signing_secret, algorithms=["HS256"],
            audience=audience, issuer="platform-control-plane",
            options={"require": ["iat", "exp"]},
        )
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid Identity context") from None
    if (claims.get("tenant_id") != tenant or claims.get("channel") != channel
            or claims.get("hostname") != request.state.tenant_hostname):
        raise HTTPException(403, "Mismatched Identity context")
    return identity_context


def document_owner(
    request: Request,
    context: Annotated[str, Depends(document_context)],
    credentials: Annotated[HTTPAuthorizationCredentials, Security(bearer_scheme)],
) -> str:
    if request.state.tenant_channel != "storefront":
        raise HTTPException(403, "Storefront required")
    return customer_subject(
        request.state.tenant_settings.identity_url, context, credentials.credentials,
        str(request.state.tenant_id),
    )


def reviewer(
    request: Request,
    context: Annotated[str, Depends(document_context)],
    credentials: Annotated[HTTPAuthorizationCredentials, Security(bearer_scheme)],
) -> UUID:
    if request.state.tenant_channel != "tenant_admin":
        raise HTTPException(403, "Tenant admin required")
    result = membership(
        f"{request.state.tenant_settings.identity_url}/api/v1/me",
        context, credentials.credentials, str(request.state.tenant_id),
    )
    staff = result.get("membership")
    roles = {"TENANT_ADMIN"}
    if request.state.tenant_settings.sample_tenant:
        roles.add("TENANT_OWNER")
    if (not isinstance(staff, dict) or staff.get("role") not in roles
            or staff.get("status") != "ACTIVE"):
        raise HTTPException(403, "Active tenant admin required")
    try:
        return UUID(str(staff.get("id")))
    except ValueError:
        raise HTTPException(403, "Invalid membership") from None
