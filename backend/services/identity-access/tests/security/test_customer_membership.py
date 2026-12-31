import json
import os
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import jwt
import psycopg
from fastapi import HTTPException, Request
from psycopg import sql

from identity_access.config.settings import Settings
from identity_access.api.routes import customer_me
from identity_access.api.dependencies import require_tenant_host, require_storefront_tenant
from identity_access.domain.models import AuthenticatedIdentity
from identity_access.main import create_app


@unittest.skipUnless(os.getenv("IDENTITY_TEST_DSN"), "Disposable PostgreSQL required")
class CustomerMembershipTests(unittest.TestCase):
    def test_same_keycloak_account_needs_membership_in_each_store(self):
        dsn = os.environ["IDENTITY_TEST_DSN"]
        issuer = "https://login.example.test/realms/test"
        subject = str(uuid4())
        identity = AuthenticatedIdentity(issuer=issuer, subject=subject,
                                         email="customer@example.test", display_name=None,
                                         realm_roles=("customer",))
        key = "test-only-membership-signing-secret-" * 2
        migration = Path("/app/migrations/002_customer_memberships.sql").read_text()
        with TemporaryDirectory() as tmp, psycopg.connect(dsn, autocommit=True) as db:
            for schema in ("lifemac_test", "llp_test"):
                name = sql.Identifier(schema)
                db.execute(sql.SQL("CREATE SCHEMA {}").format(name))
                db.execute(sql.SQL("CREATE TABLE {}.identity_schema_migrations(version int PRIMARY KEY)").format(name))
                for source in (migration, Path("/app/migrations/003_customer_profiles.sql").read_text()):
                    db.execute(sql.SQL(source).format(schema=name, runtime_role=sql.Identifier(db.info.user)))
            db.execute("INSERT INTO lifemac_test.customer_memberships (issuer,subject,email) VALUES (%s,%s,%s)",
                       (issuer, subject, identity.email))
            Path(tmp, "test.json").write_text(json.dumps({"runtime_password": "test-only"}))
            app = create_app(Settings(oidc_jwks_url="https://login.example.test/keys",
                                      tenant_context_signing_secret=key, provisioned_secrets_dir=Path(tmp),
                                      db_host=db.info.host, db_port=db.info.port))
            def visit(schema, audience="identity-storefront-api", channel="storefront", route="/api/v1/customers/me"):
                now = datetime.now(UTC)
                context = jwt.encode({
                    "iss": "platform-control-plane", "aud": audience, "iat": now,
                    "exp": now + timedelta(minutes=1), "tenant_id": str(uuid4()),
                    "hostname": f"{schema}.test", "database_name": db.info.dbname,
                    "schema_name": schema, "runtime_role": db.info.user,
                    "secret_reference": "local-volume://test.json", "channel": channel,
                }, key, algorithm="HS256")
                request = Request({"type": "http", "app": app})
                try:
                    if route == "/api/v1/me":
                        require_tenant_host(request, context)
                    else:
                        require_storefront_tenant(request, context)
                        self.assertTrue(customer_me(request, identity)["customer_id"])
                    return 200
                except HTTPException as error:
                    return error.status_code

            self.assertEqual(visit("lifemac_test"), 200)
            self.assertEqual(visit("llp_test"), 403)
            self.assertEqual(visit("lifemac_test", route="/api/v1/me"), 401)
            db.execute("INSERT INTO llp_test.customer_memberships (issuer,subject,email) VALUES (%s,%s,%s)",
                       (issuer, subject, identity.email))
            self.assertEqual(visit("llp_test"), 200)
            db.execute("UPDATE llp_test.customer_memberships SET status='REVOKED'")
            self.assertEqual(visit("llp_test"), 403)
            self.assertEqual(visit("lifemac_test"), 200)


if __name__ == "__main__":
    unittest.main()
