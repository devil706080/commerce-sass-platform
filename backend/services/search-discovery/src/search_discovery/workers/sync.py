import argparse
import logging
import random
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

from search_discovery.config.settings import bounded
from search_discovery.core.security import Tenant
from search_discovery.repositories.feed import Feed
from search_discovery.services.sync import sync, verify

log = logging.getLogger(__name__)


def run(feed: Feed) -> None:
    workers = bounded("SEARCH_WORKERS", 4, 32)
    interval = bounded("SEARCH_POLL_SECONDS", 30, 3600)
    pages = bounded("SEARCH_BATCH_PAGES", 4, 32)
    retries = {}

    def process(host):
        try:
            more = sync(feed.tenant(host), host, feed, pages)
            log.debug("sync host=%s pending=%s", host, more)
            return more
        except Exception as exc:
            log.warning("sync failed host=%s error=%s", host, type(exc).__name__)
            return None

    log.info("Search sync started workers=%d interval=%d", workers, interval)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        due = {}
        refresh = 0
        while True:
            now = time.monotonic()
            if now >= refresh:
                try:
                    due = {host: due.get(host, 0) for host in feed.hosts()}
                    retries = {h: n for h, n in retries.items() if h in due}
                except Exception as exc:
                    log.warning("discovery failed error=%s", type(exc).__name__)
                refresh = now + interval
            ready = [h for h, deadline in due.items() if deadline <= now]
            if not ready:
                time.sleep(1)
                continue
            for host, more in zip(ready, pool.map(process, ready, buffersize=workers)):
                if more is None:
                    retries[host] = min(retries.get(host, 0) + 1, 8)
                    delay = 2 ** retries[host] + random.random()
                else:
                    retries.pop(host, None)
                    delay = 1 if more else interval
                due[host] = time.monotonic() + delay


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap", nargs=3, metavar=("HOST", "TENANT", "SECRET_UUID"))
    args = parser.parse_args()
    feed = Feed()
    if args.bootstrap:
        host, tenant_id, secret = args.bootstrap
        tenant = Tenant(UUID(tenant_id), f"{UUID(secret)}.json")
        if sync(tenant, host, feed, 10000):
            raise SystemExit("Busy or incomplete. Retry bootstrap.")
        print("Verified indexed products:", verify(tenant, host, feed))
    else:
        run(feed)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
