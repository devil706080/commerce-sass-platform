"""Apply the feed migration using the provisioned Catalogue migrator only."""
import argparse
import json
import sys
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg import sql

from catalogue.config.settings import load_settings


def migrate(tenant: UUID, secret: UUID) -> None:
    settings = load_settings()
    path = settings.provisioned_secrets_dir / f"{secret}.json"
    password = json.loads(path.read_text(encoding="utf-8"))["migrator_password"]
    if not isinstance(password, str) or not password:
        raise ValueError("Missing Catalogue migration credential")
    database = f"t_{tenant.hex}"
    role = f"{database}_{settings.schema_name}"
    migration = Path(__file__).resolve().parents[3] / "migrations/004_search_feed.sql"
    with psycopg.connect(
        host=settings.db_host, port=settings.db_port, dbname=database,
        user=f"{role}_mg", password=password, connect_timeout=5,
        options="-c lock_timeout=3000 -c statement_timeout=60000",
    ) as db:
        db.execute(sql.SQL(migration.read_text(encoding="utf-8")).format(
            schema=sql.Identifier(settings.schema_name), runtime=sql.Identifier(f"{role}_rt")
        ))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tenant", type=UUID)
    parser.add_argument("secret", type=UUID)
    args = parser.parse_args()
    try:
        migrate(args.tenant, args.secret)
    except (ValueError, OSError, KeyError, psycopg.Error):
        sys.exit("Catalogue feed migration failed. Check provisioning and database readiness.")
