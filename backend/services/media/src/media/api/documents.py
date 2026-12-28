from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from media.api.routes import file_response
from media.core.customer import document_owner, reviewer
from media.repositories.documents import ReviewRepository
from media.services.documents import Documents, PrivateFiles
from media.services.images import FORMATS

router = APIRouter(prefix="/api/v1/customers/me/documents", tags=["Private documents"])


def documents(request: Request, owner: Annotated[str, Depends(document_owner)]) -> Documents:
    return Documents(request.state.tenant_settings, owner)


Service = Annotated[Documents, Depends(documents)]


@router.post("", status_code=201)
async def upload(
    request: Request, response: Response, service: Service,
    request_id: Annotated[UUID, Header(alias="Idempotency-Key")],
    content_type: Annotated[str, Header()],
) -> dict[str, UUID]:
    return await store(request, response, service, request_id, content_type, submit=False)


async def store(request, response, service, request_id, content_type, *, submit):
    if content_type not in FORMATS:
        raise HTTPException(415, "Expected a JPEG, PNG or WebP image")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > service.settings.max_upload_bytes:
            raise HTTPException(413, "Document too large")
        raw.extend(chunk)
    if not raw:
        raise HTTPException(422, "Empty document")
    try:
        document = await run_in_threadpool(
            service.store, bytes(raw), content_type, request_id, submit=submit
        )
    except LookupError:
        raise HTTPException(409, "Upload request already used") from None
    response.headers["Cache-Control"] = "private, no-store"
    return {"id": document}


@router.get("/{document}/content")
def content(document: UUID, service: Service) -> FileResponse:
    try:
        return file_response(service.content(document), "image/webp")
    except LookupError:
        raise HTTPException(404, "Document not found") from None


@router.delete("/{document}", status_code=204)
def delete(document: UUID, service: Service) -> None:
    try:
        service.delete(document)
    except LookupError:
        raise HTTPException(404, "Document not found") from None


Page = Annotated[int, Query(ge=1, le=10000)]
Reviewer = Annotated[UUID, Depends(reviewer)]


def listing(rows, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return {
        "items": [
            {"id": document, "submitted_at": date, "status": status}
            for document, date, status in rows[:10]
        ],
        "has_more": len(rows) > 10,
    }


@router.post("/submissions", status_code=201)
async def submit(
    request: Request, response: Response, service: Service,
    request_id: Annotated[UUID, Header(alias="Idempotency-Key")],
    content_type: Annotated[str, Header()],
) -> dict[str, UUID]:
    return await store(request, response, service, request_id, content_type, submit=True)


@router.get("/submissions")
def history(response: Response, service: Service, page: Page = 1):
    return listing(service.repository.history((page - 1) * 10), response)


reviews = APIRouter(prefix="/api/v1/admin/prescriptions", tags=["Prescription review"])


@reviews.get("")
def pending(request: Request, response: Response, actor: Reviewer, page: Page = 1):
    repository = ReviewRepository(request.state.tenant_settings)
    return listing(repository.pending((page - 1) * 10), response)


@reviews.get("/{document}/content")
def preview(document: UUID, request: Request, actor: Reviewer):
    settings = request.state.tenant_settings
    if not ReviewRepository(settings).can_view(document):
        raise HTTPException(404, "Submission unavailable")
    try:
        return file_response(PrivateFiles(settings).file(document), "image/webp")
    except LookupError:
        raise HTTPException(404, "Submission unavailable") from None


@reviews.put("/{document}/{decision}", status_code=204)
def decide(
    document: UUID, decision: Literal["APPROVED", "REJECTED"], request: Request, actor: Reviewer,
) -> None:
    if not ReviewRepository(request.state.tenant_settings).decide(document, actor, decision):
        raise HTTPException(409, "Submission no longer pending")
