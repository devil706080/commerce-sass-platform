import json
import time
from contextlib import contextmanager
from threading import BoundedSemaphore, Lock

import psycopg
from psycopg.rows import dict_row

from search_discovery.config.settings import bounded, database_address, secret_directory
from search_discovery.core.security import Tenant


def connect(tenant: Tenant, *, migration: bool = False):
    path = secret_directory() / tenant.secret_file
    secret = json.loads(path.read_text(encoding="utf-8"))
    password = secret["migrator_password" if migration else "runtime_password"]
    if not isinstance(password, str) or not password:
        raise ValueError("Missing database credential")
    return psycopg.connect(
        **database_address(), dbname=tenant.database, user=tenant.role("mg" if migration else "rt"),
        password=password, row_factory=dict_row,
        options="-c lock_timeout=2000" if migration else
                "-c default_transaction_read_only=on -c statement_timeout=2500 -c lock_timeout=500",
    )


class ReaderPool:
    """One process-wide budget. Never retarget a session to another tenant."""

    def __init__(self, capacity: int, ttl: int, per_tenant: int = 8):
        self.capacity = capacity
        self.ttl = ttl
        self.slots = BoundedSemaphore(capacity)
        self.lock = Lock()
        self.idle = []
        self.active = 0
        self.per_tenant = per_tenant
        self.in_use = {}

    @contextmanager
    def acquire(self, tenant: Tenant):
        if not self.slots.acquire(timeout=0.25):
            raise psycopg.OperationalError("Reader capacity reached")
        with self.lock:
            count = self.in_use.get(tenant.id, 0)
            if count >= self.per_tenant:
                self.slots.release()
                raise psycopg.OperationalError("Tenant reader capacity reached")
            self.in_use[tenant.id] = count + 1
        db = None
        try:
            with self.lock:
                self.active += 1
                now = time.monotonic()
                while self.idle and self.idle[0][0] <= now:
                    self.idle.pop(0)[2].close()
                for i, (_, owner, connection) in enumerate(self.idle):
                    if owner == tenant:
                        self.idle.pop(i)
                        db = connection
                        break
                if self.active + len(self.idle) > self.capacity:
                    self.idle.pop(0)[2].close()
            if db is None or db.closed:
                db = connect(tenant)
            with db.transaction():
                yield db
        except psycopg.Error:
            if db is not None:
                db.close()
            raise
        finally:
            with self.lock:
                self.active -= 1
                self.in_use[tenant.id] -= 1
                if not self.in_use[tenant.id]:
                    del self.in_use[tenant.id]
                if db is not None and not db.closed:
                    self.idle.append((time.monotonic() + self.ttl, tenant, db))
            self.slots.release()

    def close(self):
        with self.lock:
            for _, _, db in self.idle:
                db.close()
            self.idle.clear()


readers = ReaderPool(
    bounded("SEARCH_READER_LIMIT", 12, 128),
    bounded("SEARCH_IDLE_SECONDS", 30, 300),
    bounded("SEARCH_TENANT_READER_LIMIT", 8, 128),
)
