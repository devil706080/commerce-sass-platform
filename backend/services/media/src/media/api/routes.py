from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse

from media.api.dependencies import admin_service, storefront_service
from media.services.media import MediaService

router = APIRouter()


def content_response(media: MediaService, asset_id: UUID) -> FileResponse:
    try:
        path, content_type = media.content(asset_id)
    except LookupError:
        raise HTTPException(404, "Media asset not found") from None
    return file_response(path, content_type)


def file_response(path: Path, content_type: str) -> FileResponse:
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
