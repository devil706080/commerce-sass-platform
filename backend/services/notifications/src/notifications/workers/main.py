import logging
import random
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from pika.exceptions import AMQPError

from notifications.config.settings import number
from notifications.services.delivery import dispatch
from notifications.services.discovery import Directory
from notifications.workers import broker

log = logging.getLogger(__name__)


def schedule(conn, ch, directory, maximum):
    ch.confirm_delivery()
    limit = number("NOTIFICATIONS_BATCH_SIZE", 100, 500)
    lease = number("NOTIFICATIONS_LEASE_SECONDS", 120, 3600)
    idle = number("NOTIFICATIONS_POLL_SECONDS", 10, 300)
    refresh = 0
    due = {}
    while True:
        now = time.monotonic()
        if now >= refresh:
            due = {host: due.get(host, 0) for host in directory.hosts()}
            refresh = now + 30
        active = False
        for host, deadline in due.items():
            if deadline > time.monotonic():
                continue
            conn.process_data_events(time_limit=0)
            try:
                tenant = directory.resolve(host)
                more = dispatch(
                    tenant, host, lambda batch: broker.publish(ch, batch), limit, maximum, lease
                )
            except AMQPError:
                raise
            except Exception as exc:  # noqa: BLE001 - isolate one tenant's outage
                log.warning("Tenant dispatch deferred error=%s", type(exc).__name__)
                more = False
            due[host] = time.monotonic() + (0 if more else idle)
            active = active or more
        if not active:
            conn.sleep(1)


def run(publisher):
    directory = Directory()
    maximum = number("NOTIFICATIONS_MAX_ATTEMPTS", 5, 20)
    while True:
        try:
            with closing(broker.connection()) as conn:
                ch = broker.channel(conn)
                log.info("Notification %s ready", "publisher" if publisher else "consumer")
                if publisher:
                    schedule(conn, ch, directory, maximum)
                else:
                    broker.receive(ch, directory, maximum)
        except Exception as exc:  # noqa: BLE001 - supervise the broker connection
            log.warning("Worker reconnecting error=%s", type(exc).__name__)
            time.sleep(3 + random.random() * 3)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("pika").setLevel(logging.CRITICAL)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    workers = number("NOTIFICATIONS_WORKERS", 2, 16)
    with ThreadPoolExecutor(max_workers=workers + 1) as pool:
        list(pool.map(run, [True] + [False] * workers))
