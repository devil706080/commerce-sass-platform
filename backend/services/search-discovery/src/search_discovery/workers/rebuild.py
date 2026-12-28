"""Operator-only import of a complete, tenant-bound JSON Lines snapshot."""
import argparse
import sys
from uuid import UUID

import psycopg

from search_discovery.core.security import Tenant
from search_discovery.migrations.runner import migrate
from search_discovery.repositories.index import rebuild


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tenant", type=UUID)
    parser.add_argument("secret", type=UUID)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate")
    snapshot = commands.add_parser("rebuild")
    snapshot.add_argument("revision", type=int)
    snapshot.add_argument("count", type=int)
    args = parser.parse_args()
    tenant = Tenant(args.tenant, f"{args.secret}.json")
    if args.command == "migrate":
        migrate(tenant)
    else:
        rebuild(tenant, args.revision, args.count, sys.stdin)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, psycopg.Error):
        sys.exit("Search job failed. Check provisioning, database access and snapshot integrity.")
