import hmac
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, SecretStr
from sqlalchemy import text
from sqlalchemy.orm import Session

from platform_control_plane.api.dependencies import get_session
from platform_control_plane.api.schemas.provisioning import ServiceKey

router = APIRouter(prefix="/_internal", include_in_schema=False)
SessionDep = Annotated[Session, Depends(get_session)]

ContextChannel = Literal["tenant_admin", "storefront", "checkout"]
AUDIENCES: dict[ServiceKey, str] = {
    "identity_access": "identity-api",
    "catalogue_fixture": "catalogue-api",
    "inventory_fixture": "inventory-api",
    "media_fixture": "media-api",
    "cart": "cart-api",
    "pricing": "pricing-api",
    "orders": "orders-api",
    "checkout": "checkout-api",
    "search": "search-api",
    "notifications": "notifications-api",
}
STOREFRONT_SERVICE_KEYS: frozenset[str] = frozenset(
    {"catalogue_fixture", "cart", "pricing", "media_fixture", "inventory_fixture", "checkout", "identity_access", "search", "notifications"}
)


class TenantContextResponse(BaseModel):
    token: str
    expires_in: int = 60


class VerifiedDomainsResponse(BaseModel):
    hostnames: list[str]


def _secret(request: Request, name: str) -> str:
    value = getattr(request.app.state.settings, name)
    if not isinstance(value, SecretStr) or not value.get_secret_value():
        raise HTTPException(status_code=503, detail="Tenant context service is unavailable")
    return value.get_secret_value()


def _require_broker(request: Request, authorization: str | None) -> None:
    expected = _secret(request, "tenant_context_broker_token")
    supplied = authorization.removeprefix("Bearer ") if authorization else ""
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Internal authentication required")


def _verified_active_domains(session: Session, purpose: str) -> list[str]:
    return list(
        session.execute(
            text(
                "SELECT d.hostname FROM tenant_domains d "
                "JOIN tenants t ON t.id=d.tenant_id "
                "WHERE d.purpose=:purpose AND d.verification_status='VERIFIED' "
                "AND t.status='ACTIVE' ORDER BY d.hostname"
            ),
            {"purpose": purpose},
        )
        .scalars()
        .all()
    )


@router.get("/tenant-admin-domains", response_model=VerifiedDomainsResponse)
def tenant_admin_domains(
    request: Request,
    session: SessionDep,
    authorization: Annotated[str | None, Header()] = None,
) -> VerifiedDomainsResponse:
    _require_broker(request, authorization)
    return VerifiedDomainsResponse(hostnames=_verified_active_domains(session, "TENANT_ADMIN"))


@router.get("/storefront-domains", response_model=VerifiedDomainsResponse)
def storefront_domains(
    request: Request,
    session: SessionDep,
    authorization: Annotated[str | None, Header()] = None,
) -> VerifiedDomainsResponse:
    _require_broker(request, authorization)
    return VerifiedDomainsResponse(hostnames=_verified_active_domains(session, "STOREFRONT"))


@router.post("/tenant-context", response_model=TenantContextResponse)
def issue_tenant_context(
    service_key: ServiceKey,
    request: Request,
    session: SessionDep,
    channel: ContextChannel = "tenant_admin",
    authorization: Annotated[str | None, Header()] = None,
    forwarded_host: Annotated[str | None, Header(alias="X-Forwarded-Host")] = None,
) -> TenantContextResponse:
    if service_key == "search" and channel != "storefront":
        raise HTTPException(status_code=403, detail="Search requires the storefront channel")
    if service_key == "orders" and channel not in {"checkout", "tenant_admin"}:
        raise HTTPException(status_code=403, detail="Invalid Orders channel")
    if channel == "checkout" and service_key not in {"cart", "orders", "inventory_fixture"}:
        raise HTTPException(status_code=403, detail="Service is unavailable through checkout")
    if channel == "checkout":
        expected = _secret(request, "orders_checkout_token")
        supplied = authorization.removeprefix("Bearer ") if authorization else ""
        if not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
            raise HTTPException(status_code=401, detail="Checkout service authentication required")
    else:
        _require_broker(request, authorization)
    if service_key == "checkout" and channel != "storefront":
        raise HTTPException(status_code=403, detail="Checkout requires the storefront channel")
    if channel == "storefront" and service_key not in STOREFRONT_SERVICE_KEYS:
        raise HTTPException(
            status_code=403,
            detail="Service is not available through the storefront channel",
        )
    hostname = (forwarded_host or "").split(",", 1)[0].split(":", 1)[0].strip().lower().rstrip(".")
    if not hostname:
        raise HTTPException(status_code=400, detail="Tenant hostname is required")
    row = (
        session.execute(
            text(
                "SELECT t.id AS tenant_id,t.initial_owner_email,"
                "t.prescription_requested,"
                "(t.prescription_requested AND t.prescription_cleared) AS prescription_management,"
                "d.hostname,s.database_name,s.schema_name,"
                "s.runtime_role,s.secret_reference FROM tenant_domains d "
                "JOIN tenants t ON t.id=d.tenant_id "
                "JOIN tenant_service_databases s ON s.tenant_id=t.id AND s.service_key=:service "
                "JOIN tenant_service_readiness r ON r.tenant_id=t.id AND r.service_key=:service "
                "WHERE d.hostname=:hostname AND d.purpose=:purpose "
                "AND d.verification_status='VERIFIED' AND t.status='ACTIVE' "
                "AND s.status='INFRASTRUCTURE_READY' AND r.migration_status='MIGRATED' "
                "AND r.smoke_status='PASSED'"
            ),
            {
                "hostname": hostname,
                "service": service_key,
                "purpose": "STOREFRONT" if channel in ("storefront", "checkout") else "TENANT_ADMIN",
            },
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Active tenant service context not found")
    now = datetime.now(UTC)
    context = dict(row)
    if service_key != "media_fixture":
        context.pop("prescription_requested", None)
    if service_key not in {"media_fixture", "checkout", "catalogue_fixture"}:
        context.pop("prescription_management", None)
    context["tenant_id"] = str(context["tenant_id"])
    owner_email = context.pop("initial_owner_email", None)
    claims = {
        **context,
        "iss": "platform-control-plane",
        "aud": (
            "inventory-availability-api"
            if service_key == "inventory_fixture" and channel == "storefront"
            else "inventory-reservations-api"
            if service_key == "inventory_fixture" and channel == "checkout"
            else "identity-storefront-api"
            if service_key == "identity_access" and channel == "storefront"
            else AUDIENCES[service_key]
        ),
        "channel": channel,
        "iat": now,
        "exp": now + timedelta(seconds=60),
    }
    if service_key == "identity_access" and channel == "tenant_admin" and owner_email:
        claims["initial_owner_email"] = owner_email
    token = jwt.encode(claims, _secret(request, "tenant_context_signing_secret"), algorithm="HS256")
    return TenantContextResponse(token=token)
