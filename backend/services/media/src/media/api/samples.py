"""Single-process local review exercise. No document storage or upload endpoints."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response

from media.api.documents import Page, Reviewer, listing
from media.core.customer import document_owner

Owner = Annotated[str, Depends(document_owner)]
CUSTOMER = "/api/v1/customers/me/documents/submissions"
ADMIN = "/api/v1/admin/prescriptions"


@dataclass
class Sample:
    owner: str
    key: UUID
    created: datetime
    status: str = "PENDING"


def sample_router() -> APIRouter:
    router = APIRouter()
    # Async handlers never yield while reading or updating this bounded test queue.
    samples: dict[UUID, Sample] = {}

    def batch(response: Response, page: int, owner: str | None = None):
        rows = [
            (uid, item.created, item.status) for uid, item in samples.items()
            if (item.owner == owner if owner is not None else item.status == "PENDING")
        ]
        if owner is not None:
            rows.reverse()
        start = (page - 1) * 10
        return {"sample": True, **listing(rows[start:start + 11], response)}

    @router.get(CUSTOMER)
    async def history(owner: Owner, response: Response, page: Page = 1):
        return batch(response, page, owner)

    @router.post(CUSTOMER + "/sample", status_code=201)
    async def submit(
        request: Request, owner: Owner, response: Response,
        key: Annotated[UUID, Header(alias="Idempotency-Key")],
    ):
        async for chunk in request.stream():
            if chunk:
                raise HTTPException(415, "Samples do not accept files or text")
        response.headers["Cache-Control"] = "private, no-store"
        for uid, item in samples.items():
            if item.owner == owner and item.key == key:
                return {"id": uid}
        if len(samples) >= 500:
            raise HTTPException(429, "Sample queue full")
        uid = uuid4()
        samples[uid] = Sample(owner, key, datetime.now(UTC))
        return {"id": uid}

    @router.get(ADMIN)
    async def pending(actor: Reviewer, response: Response, page: Page = 1):
        return batch(response, page)

    @router.put(ADMIN + "/{document}/{decision}", status_code=204)
    async def decide(document: UUID, decision: Literal["APPROVED", "REJECTED"], actor: Reviewer):
        item = samples.get(document)
        if not item or item.status != "PENDING":
            raise HTTPException(409, "Sample no longer pending")
        item.status = decision

    return router
