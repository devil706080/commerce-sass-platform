from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from media.services.images import encode_image

from media.config.settings import Settings
from media.repositories.postgres import MediaRepository


class MediaService:
    def __init__(self, settings: Settings):
        self.settings, self.repository = settings, MediaRepository(settings)

    async def upload(self, upload: UploadFile):
        raw = await upload.read(self.settings.max_upload_bytes + 1)
        if not raw or len(raw) > self.settings.max_upload_bytes:
            raise HTTPException(413, "Empty or oversized image")
        return await run_in_threadpool(self._store, raw, upload.content_type or "", upload.filename)

    def _store(self, raw: bytes, content_type: str, filename: str | None):
        width, height, encoded = encode_image(raw, content_type, self.settings.max_pixels)
        asset_id = uuid4()
        key = f"{asset_id}.webp"
        target = self.settings.storage_root / key
        self.settings.storage_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with target.open("xb") as output_file:
            output_file.write(encoded)
        try:
            self.repository.create(
                asset_id, filename or "image", len(encoded), width, height, key
            )
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return {
            "id": asset_id,
            "content_type": "image/webp",
            "byte_size": len(encoded),
            "width": width,
            "height": height,
            "url": f"/api/v1/media/{asset_id}/content",
        }

    def content(self, asset_id: UUID):
        key, content_type, *_ = self.repository.get(asset_id)
        path = self._asset_path(asset_id, key)
        if content_type != "image/webp":
            raise LookupError("Media asset not found")
        if not path.is_file():
            raise LookupError("Media asset not found")
        return path, content_type

    def _asset_path(self, asset_id: UUID, key: str) -> Path:
        root = self.settings.storage_root.resolve()
        path = root / f"{asset_id}.webp"
        if key != path.name or path.is_symlink():
            raise LookupError("Media asset not found")
        return path

    def delete(self, asset_id: UUID):
        key, *_ = self.repository.get(asset_id)
        path = self._asset_path(asset_id, key)
        self.repository.delete(asset_id)
        path.unlink(missing_ok=True)
