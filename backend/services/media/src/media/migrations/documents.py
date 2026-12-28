"""Apply Media 002 and 003 using only the provisioned tenant Media migrator."""
import argparse
import json
import sys
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg import sql

from media.config.settings import load_settings


def migrate(tenant: UUID, reference: UUID) -> None:
    settings = load_settings()
    secret = settings.provisioned_secrets_dir / f"{reference}.json"
    if secret.is_symlink():
        raise ValueError("Invalid Media secret reference")
    password = json.loads(secret.read_text(encoding="utf-8"))["migrator_password"]
    if not isinstance(password, str) or not password:
        raise ValueError("Missing Media migration credential")
    database = f"t_{tenant.hex}"
    role = f"{database}_{settings.schema}"
    folder = Path(__file__).resolve().parents[3] / "migrations"
    with psycopg.connect(
        host=settings.db_host, port=settings.db_port, dbname=database, user=f"{role}_mg",
        password=password, connect_timeout=3,
        options="-c lock_timeout=3000 -c statement_timeout=30000",
    ) as db:
        for name in ("002_private_documents.sql", "003_prescription_submissions.sql"):
            db.execute(sql.SQL((folder / name).read_text(encoding="utf-8")).format(
                schema=sql.Identifier(settings.schema), runtime=sql.Identifier(f"{role}_rt")
            ))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tenant", type=UUID)
    parser.add_argument("reference", type=UUID)
    args = parser.parse_args()
    try:
        migrate(args.tenant, args.reference)
    except (KeyError, ValueError, OSError, psycopg.Error):
        sys.exit("Media migration failed. Check the tenant provisioning and database settings.")
