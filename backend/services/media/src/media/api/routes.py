from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from media.auth import Identity, require_storefront_context, require_tenant_admin
from media.service import MediaService

router = APIRouter()


def admin_service(
    request: Request, _identity: Annotated[Identity, Depends(require_tenant_admin)]
) -> MediaService:
    return MediaService(request.state.tenant_settings)


def storefront_service(
    request: Request, _context: Annotated[None, Depends(require_storefront_context)]
) -> MediaService:
    return MediaService(request.state.tenant_settings)


def content_response(media: MediaService, asset_id: UUID) -> FileResponse:
    try:
        path, content_type = media.content(asset_id)
    except LookupError:
        raise HTTPException(404, "Media asset not found") from None
    return FileResponse(
        path,
        media_type=content_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/api/v1/media", status_code=201)
async def upload_media(
    file: UploadFile, media: Annotated[MediaService, Depends(admin_service)]
):
    return await media.upload(file)


@router.delete("/api/v1/media/{asset_id}", status_code=204)
def delete_media(
    asset_id: UUID, media: Annotated[MediaService, Depends(admin_service)]
):
    try:
        media.delete(asset_id)
    except LookupError:
        raise HTTPException(404, "Media asset not found") from None


@router.get("/api/v1/media/{asset_id}/content")
def admin_content(
    asset_id: UUID, media: Annotated[MediaService, Depends(admin_service)]
):
    return content_response(media, asset_id)


@router.get("/api/v1/store/media/{asset_id}/content")
def storefront_content(
    asset_id: UUID, media: Annotated[MediaService, Depends(storefront_service)]
):
    return content_response(media, asset_id)
