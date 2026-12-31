import argparse
from pathlib import Path
from uuid import UUID

from psycopg import sql

from notifications.core.security import Tenant
from notifications.repositories.database import connect


def migrate(tenant):
    with connect(tenant, migrate=True) as db:
        for path in sorted((Path(__file__).parents[3] / "migrations").glob("*.sql")):
            db.execute(
                sql.SQL(path.read_text()).format(
                    schema=sql.Identifier("notifications"),
                    runtime_role=sql.Identifier(tenant.role("rt")),
                )
            )
    with connect(tenant) as db:
        db.execute("SELECT event_id FROM notifications.messages LIMIT 0")
        db.execute("SELECT outcome FROM notifications.attempts LIMIT 0")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tenant", type=UUID)
    parser.add_argument("secret", type=UUID)
    args = parser.parse_args()
    migrate(Tenant(args.tenant, f"{args.secret}.json"))
