from psycopg.errors import UniqueViolation

from orders.repositories.postgres import PurchaseConflict, connect
from orders.repositories.refunds import RefundRepository

TRANSITIONS = {
    "PENDING": {"APPROVED", "REJECTED"},
    "APPROVED": {"PROCESSING"},
    "PROCESSING": {"COMPLETED"},
}


def record_refund(access, refund_id, staff, change):
    settings, schema, _ = access
    with connect(settings) as db:
        repo = RefundRepository(db, schema)
        current = repo.lock_current(refund_id)
        stage = current["stage"] if current else "PENDING"
        same_staff = current and str(current["staff_id"]) == str(staff)
        if same_staff and all(current[k] == v for k, v in change.model_dump().items()):
            return
        if change.stage not in TRANSITIONS.get(stage, ()):
            raise PurchaseConflict("Refund status changed. Refresh before taking action.")
        if stage == "PROCESSING" and not same_staff:
            raise PurchaseConflict("Only the staff member who started this payout can record it.")
        try:
            repo.record(refund_id, staff, change)
        except UniqueViolation:
            raise PurchaseConflict("This payout reference has already been recorded.") from None
