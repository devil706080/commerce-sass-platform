"""Operator-only retry of one exhausted delivery in the verified tenant."""

import argparse
from uuid import UUID

from notifications.repositories.database import connect
from notifications.repositories.messages import replay
from notifications.services.discovery import Directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hostname")
    parser.add_argument("tenant_id", type=UUID)
    parser.add_argument("event_id", type=UUID)
    parser.add_argument("recipient_id", type=UUID)
    parser.add_argument("audience", choices=["customer", "staff"])
    args = parser.parse_args()
    tenant = Directory().resolve(args.hostname)
    if tenant.id != args.tenant_id:
        raise SystemExit("Tenant binding mismatch")
    with connect(tenant) as db:
        if not replay(db, args.event_id, args.recipient_id, args.audience):
            raise SystemExit("No matching exhausted delivery")
    print("Delivery requeued")


if __name__ == "__main__":
    main()
