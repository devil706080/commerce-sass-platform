from typing import Annotated
from uuid import UUID

from identity_access.repositories.profile import CustomerProfile

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import StringConstraints

from identity_access.api.schemas import (
    AddressInput,
    ProfileInput,
    CustomerEnrollment,
    InvitationCreate,
    InvitationResponse,
    MembershipResponse,
    MeResponse,
)
from identity_access.services.identity import IdentityService
from identity_access.core.security import require_identity
from identity_access.api.dependencies import require_storefront_tenant, require_tenant_host
from identity_access.domain.models import AuthenticatedIdentity, StaffRole
from identity_access.repositories.postgres import IdentityRepository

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


@customer_router.post("/me")
def register_customer(request: Request, identity: IdentityDep):
    settings = request.state.tenant_settings
    allowed = ((settings.google_enabled and identity.provider == "google")
               or (settings.email_signup and identity.provider is None))
    if (not allowed or not settings.storefront_client or identity.client_id != settings.storefront_client
            or "customer" not in identity.realm_roles or not identity.email or len(identity.email) > 320
            or {"tenant-admin", "tenant-staff", "platform-operator"}.intersection(identity.realm_roles)):
        raise HTTPException(403, "Verified storefront customer sign-in required")
    IdentityRepository(settings).register_customer(identity)
    return customer_me(request, identity)


@customer_router.get("/me")
def customer_me(request: Request, identity: IdentityDep):
    repository = IdentityRepository(request.state.tenant_settings)
    membership = repository.customer_membership(identity.issuer, identity.subject)
    if "customer" not in identity.realm_roles or not membership or membership["status"] != "ACTIVE":
        raise HTTPException(403, "This account is not registered with this store")
    return {"tenant_id": request.state.tenant_settings.tenant_id, "subject": identity.subject,
            "customer_id": membership["customer_id"]}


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


@router.post("/customers/lookup")
def lookup_customers(
    request: Request, manager: CustomerManager,
    subjects: Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=255)]],
                        Body(min_length=1, max_length=50)],
):
    return IdentityRepository(request.state.tenant_settings).lookup_customers(manager.issuer, subjects)


@router.post("/customers", status_code=201)
def enroll_customer(request: Request, payload: CustomerEnrollment, manager: CustomerManager):
    return IdentityRepository(request.state.tenant_settings).enroll_customer(
        manager.issuer, str(payload.subject), payload.email.casefold(),
    )


def active_profile(request: Request, identity: IdentityDep):
    if "customer" not in identity.realm_roles:
        raise HTTPException(403, "Customer access required")
    repository = IdentityRepository(request.state.tenant_settings)
    with repository.profile(identity.issuer, identity.subject, writing=request.method != "GET") as profile:
        if profile is None:
            raise HTTPException(403, "This account is not registered with this store")
        yield profile


Profile = Annotated[CustomerProfile, Depends(active_profile, scope="function")]


@customer_router.get("/me/profile")
def get_profile(profile: Profile):
    return profile.read()


@customer_router.put("/me/profile")
def update_profile(payload: ProfileInput, profile: Profile):
    profile.update(payload.name, payload.phone)
    return profile.read()


@customer_router.post("/me/addresses", status_code=201)
def add_address(payload: AddressInput, profile: Profile):
    profile.save_address(None, payload.label, payload.address.model_dump(), payload.is_default)
    return profile.read()


@customer_router.put("/me/addresses/{address_id}")
def update_address(address_id: UUID, payload: AddressInput, profile: Profile):
    if not profile.save_address(address_id, payload.label, payload.address.model_dump(), payload.is_default):
        raise HTTPException(404, "Address not found")
    return profile.read()


@customer_router.delete("/me/addresses/{address_id}")
def remove_address(address_id: UUID, profile: Profile):
    if not profile.delete_address(address_id):
        raise HTTPException(404, "Address not found")
    return profile.read()
