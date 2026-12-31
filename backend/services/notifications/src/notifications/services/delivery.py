from notifications.domain import Batch
from notifications.repositories import messages
from notifications.repositories.database import connect


def dispatch(tenant, host, publish, limit, maximum, lease_seconds):
    with connect(tenant) as db:
        expired = messages.expired(db)
        if expired:
            messages.retry(db, expired["lease"], maximum, timeout=True)
        if not messages.capacity(db, limit * 4):
            return False
        lease = messages.claim(db, limit, lease_seconds)
    if not lease:
        return False
    try:
        publish(Batch(tenant_id=tenant.id, hostname=host, lease=lease))
    except Exception:
        # A lost confirm can still mean publication succeeded. Invalidate the old lease.
        with connect(tenant) as db:
            messages.release(db, lease)
        raise
    return True


def consume(batch, tenant, maximum):
    if tenant.id != batch.tenant_id:
        raise ValueError("Tenant mismatch")
    try:
        with connect(tenant) as db:
            return messages.deliver(db, batch.lease)
    except Exception:
        # If storage is also down the lease will expire and the scheduler recovers it.
        with connect(tenant) as db:
            messages.retry(db, batch.lease, maximum)
        raise
