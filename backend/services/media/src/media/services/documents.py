from pathlib import Path
from uuid import UUID, uuid4

from media.config.settings import Settings
from media.repositories.documents import DocumentRepository
from media.services.images import encode_image


class PrivateFiles:
    def __init__(self, settings: Settings):
        self.settings = settings

    def _path(self, document: UUID) -> Path:
        folder = self.settings.storage_root / "private"
        path = folder / f"{document}.webp"
        if folder.is_symlink() or path.is_symlink() or path.resolve() != path:
            raise LookupError("Document unavailable")
        return path


    def file(self, document: UUID) -> Path:
        path = self._path(document)
        if not path.is_file():
            raise LookupError("Document unavailable")
        return path


class Documents(PrivateFiles):
    def __init__(self, settings: Settings, subject: str):
        super().__init__(settings)
        self.repository = DocumentRepository(settings, subject)

    def store(self, raw: bytes, content_type: str, request_id: UUID, *, submit: bool = False) -> UUID:
        _, _, encoded = encode_image(raw, content_type, self.settings.max_pixels)
        document = uuid4()
        path = self._path(document)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        output = path.open("xb")
        try:
            with output:
                path.chmod(0o600)
                output.write(encoded)
            saved = self.repository.record(document, request_id, len(encoded), submit=submit)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        if saved != document:
            path.unlink(missing_ok=True)
        return saved

    def content(self, document: UUID) -> Path:
        self.repository.require_owned(document)
        return self.file(document)

    def delete(self, document: UUID) -> None:
        path = self._path(document)
        self.repository.remove(document)
        path.unlink(missing_ok=True)
