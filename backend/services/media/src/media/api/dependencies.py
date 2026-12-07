from typing import Annotated

from fastapi import Depends, Request

from media.core.security import Identity, require_storefront_context, require_tenant_admin
from media.services.media import MediaService


def admin_service(
    request: Request, _identity: Annotated[Identity, Depends(require_tenant_admin)]
) -> MediaService:
    return MediaService(request.state.tenant_settings)


def storefront_service(
    request: Request, _context: Annotated[None, Depends(require_storefront_context)]
) -> MediaService:
    return MediaService(request.state.tenant_settings)
