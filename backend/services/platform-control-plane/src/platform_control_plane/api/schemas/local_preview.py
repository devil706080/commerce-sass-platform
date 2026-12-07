from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class LocalPreview(BaseModel):
    tenant_id: UUID
    hostname: str
    purpose: Literal["STOREFRONT", "TENANT_ADMIN"]
    display_name: str
    tenant_status: Literal["PENDING", "PROVISIONING", "ACTIVE"]
    domain_status: Literal["VERIFIED"]
    notice: str = "Local preview only; not tenant authorization or database routing authority."


class LocalTenantAdminContext(BaseModel):
    tenant_id: UUID
    hostname: str
    purpose: Literal["STOREFRONT", "TENANT_ADMIN"]
    display_name: str
    fallback_initials: str
    theme_key: str
    palette: dict[str, str]
    tenant_status: Literal["ACTIVE"]
    domain_status: Literal["VERIFIED"]
    notice: str = (
        "Local branding context only; it is not an authorization or database-routing authority."
    )


class PublicStorefrontContext(BaseModel):
    hostname: str
    display_name: str
    fallback_initials: str
    theme_key: str
    palette: dict[str, str]
    logo_media_id: UUID | None
