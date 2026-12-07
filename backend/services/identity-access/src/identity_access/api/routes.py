from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from identity_access.api.schemas import (
    CustomerEnrollment,
    InvitationCreate,
    InvitationResponse,
    MembershipResponse,
    MeResponse,
)
from identity_access.application.service import IdentityService
from identity_access.dependencies.auth import require_identity
from identity_access.dependencies.tenant import require_storefront_tenant, require_tenant_host
from identity_access.domain.models import AuthenticatedIdentity, StaffRole
from identity_access.infrastructure.repository import IdentityRepository

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_tenant_host)])
IdentityDep = Annotated[AuthenticatedIdentity, Depends(require_identity)]


def service(request: Request) -> IdentityService:
    return IdentityService(IdentityRepository(request.state.tenant_settings))


@router.post("/staff/invitations", response_model=InvitationResponse, status_code=201)
def create_invitation(
    payload: InvitationCreate,
    identity: IdentityDep,
    application: Annotated[IdentityService, Depends(service)],
) -> dict[str, object]:
    return application.invite(payload.email, payload.role, identity)


@router.post("/staff/invitations/accept", response_model=MeResponse)
def accept_invitation(
    request: Request,
    identity: IdentityDep,
    application: Annotated[IdentityService, Depends(service)],
) -> MeResponse:
    membership = application.accept(identity)
    return MeResponse(
        tenant_id=request.state.tenant_settings.tenant_id,
        membership=MembershipResponse.model_validate(membership, from_attributes=True),
    )


@router.get("/me", response_model=MeResponse)
def me(
    request: Request,
    identity: IdentityDep,
    application: Annotated[IdentityService, Depends(service)],
) -> MeResponse:
    membership = application.resolve_membership(
        identity, request.state.tenant_settings.initial_owner_email
    )
    return MeResponse(
        tenant_id=request.state.tenant_settings.tenant_id,
        membership=MembershipResponse.model_validate(membership, from_attributes=True),
    )


@router.get("/staff", response_model=list[MembershipResponse])
def list_staff(
    identity: IdentityDep,
    application: Annotated[IdentityService, Depends(service)],
) -> list[MembershipResponse]:
    return [
        MembershipResponse.model_validate(item, from_attributes=True)
        for item in application.list_staff(identity)
    ]

customer_router = APIRouter(prefix="/api/v1/customers", dependencies=[Depends(require_storefront_tenant)])


@customer_router.get("/me")
def customer_me(request: Request, identity: IdentityDep):
    repository = IdentityRepository(request.state.tenant_settings)
    membership = repository.customer_membership(identity.issuer, identity.subject)
    if "customer" not in identity.realm_roles or not membership or membership["status"] != "ACTIVE":
        raise HTTPException(403, "This account is not registered with this store")
    return {"tenant_id": request.state.tenant_settings.tenant_id, "subject": identity.subject}


def require_customer_manager(identity: IdentityDep, application: Annotated[IdentityService, Depends(service)]):
    membership = application.require_active_membership(identity)
    if membership.role not in {StaffRole.TENANT_OWNER, StaffRole.TENANT_ADMIN}:
        raise HTTPException(403, "Customer management permission required")
    return identity


CustomerManager = Annotated[AuthenticatedIdentity, Depends(require_customer_manager)]


@router.get("/customers")
def list_customers(request: Request, manager: CustomerManager,
                   after: Annotated[str, Query(max_length=255)] = "",
                   limit: Annotated[int, Query(ge=1, le=100)] = 50):
    return IdentityRepository(request.state.tenant_settings).list_customers(manager.issuer, after, limit)


@router.post("/customers", status_code=201)
def enroll_customer(request: Request, payload: CustomerEnrollment, manager: CustomerManager):
    return IdentityRepository(request.state.tenant_settings).enroll_customer(
        manager.issuer, str(payload.subject), payload.email.casefold(),
    )
