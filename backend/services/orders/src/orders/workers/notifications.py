import argparse
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID, uuid4

import httpx

from orders.repositories.postgres import connect
from orders.repositories.relay import RelayRepository
from orders.services.notifications import NotificationClient


def dispatch(client, host):
    try:
        tenant, settings = client.resolve(host)
        lease = uuid4()
        with connect(settings) as db:
            rows = RelayRepository(db, "orders").claim(lease, 50)
        if not rows:
            return False
        success = False
        try:
            client.send(host, tenant, rows)
            success = True
        finally:
            with connect(settings) as db:
                RelayRepository(db, "orders").finish(lease, [r["id"] for r in rows], success)
            if not success:
                logging.warning("Notification retry tenant=%s event=%s attempts=%d",
                                tenant, rows[0]["id"], rows[0]["notification_attempts"]+1)
        return len(rows) == 50
    except Exception as exc:
        logging.warning("Notification dispatch failed (%s)", type(exc).__name__)
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay", nargs=3, metavar=("HOST", "TENANT_UUID", "EVENT_UUID"))
    args = parser.parse_args()
    workers = min(16, max(1, int(os.getenv("ORDERS_RELAY_WORKERS", "2"))))
    with httpx.Client(timeout=4, trust_env=False) as http, ThreadPoolExecutor(workers) as pool:
        client = NotificationClient(http)
        if args.replay:
            host, expected, event = args.replay
            tenant, settings = client.resolve(host)
            if UUID(tenant) != UUID(expected):
                raise SystemExit("Tenant mismatch")
            with connect(settings) as db:
                print("Requeued", RelayRepository(db, "orders").replay(UUID(event)))
            return
        while True:
            try:
                hosts = client.hosts()
                busy = sum(pool.map(lambda h: dispatch(client, h), hosts, buffersize=workers*2))
                Path("/tmp/relay-heartbeat").touch()
                time.sleep(0.5 if busy else 5)
            except Exception as exc:
                logging.warning("Notification discovery unavailable (%s)", type(exc).__name__)
                time.sleep(10)


if __name__ == "__main__":
    main()
