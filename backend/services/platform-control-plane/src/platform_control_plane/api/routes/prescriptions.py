from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from platform_control_plane.api.dependencies import get_session
from platform_control_plane.api.schemas.prescriptions import (
    PrescriptionPreference,
    PrescriptionSettings,
)
from platform_control_plane.core.security import Operator, require_operator

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_operator)])
SessionDep = Annotated[Session, Depends(get_session)]
_PATH = "/tenants/{tenant_id}/prescriptions"


def _settings(session: Session, tenant_id: UUID, *, lock: bool = False) -> PrescriptionSettings:
    query = (
        "SELECT id AS tenant_id, status = 'ACTIVE' AS active, "
        "prescription_requested AS requested, prescription_cleared AS cleared, "
        "prescription_revision AS revision FROM tenants WHERE id = :tenant"
    )
    row = session.execute(
        text(query + (" FOR UPDATE" if lock else "")), {"tenant": tenant_id}
    ).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Tenant not found")
    return PrescriptionSettings.model_validate(dict(row))


@router.get(_PATH)
def get_settings(tenant_id: UUID, session: SessionDep) -> PrescriptionSettings:
    return _settings(session, tenant_id)


@router.put(_PATH)
def update_settings(
    tenant_id: UUID,
    payload: PrescriptionPreference,
    session: SessionDep,
    operator: Annotated[Operator, Depends(require_operator)],
) -> PrescriptionSettings:
    current = _settings(session, tenant_id, lock=True)
    if payload.requested == current.requested:
        return current
    if payload.revision != current.revision:
        raise HTTPException(409, "Settings changed. Refresh before saving.")
    if payload.requested and not current.active:
        raise HTTPException(409, "Activate the tenant before requesting prescriptions.")

    session.execute(
        text(
            "UPDATE tenants SET prescription_requested = :requested, "
            "prescription_revision = prescription_revision + 1, updated_at = now() "
            "WHERE id = :tenant"
        ),
        {"tenant": tenant_id, "requested": payload.requested},
    )
    session.execute(
        text(
            "INSERT INTO tenant_audit_events (id, tenant_id, action, actor_issuer, actor_subject) "
            "VALUES (:id, :tenant, :action, :issuer, :subject)"
        ),
        {
            "id": uuid4(),
            "tenant": tenant_id,
            "action": "PRESCRIPTIONS_REQUESTED" if payload.requested else "PRESCRIPTIONS_DISABLED",
            "issuer": operator.issuer,
            "subject": operator.subject,
        },
    )
    result = _settings(session, tenant_id)
    session.commit()
    return result
