import os
import unittest
from unittest.mock import patch

from identity_access.infrastructure import keycloak_sync


class KeycloakSyncTests(unittest.TestCase):
    def test_origin_template_preserves_verified_hostname(self) -> None:
        self.assertEqual(
            keycloak_sync._origin("http://{hostname}:3002", "shop-a.localhost"),
            "http://shop-a.localhost:3002",
        )
        with self.assertRaisesRegex(RuntimeError, "only"):
            keycloak_sync._origin("http://{tenant}:3002", "shop-a.localhost")
        with self.assertRaisesRegex(RuntimeError, "exact"):
            keycloak_sync._origin("http://{hostname}:3002/login", "shop-a.localhost")

    def test_domain_contract_fails_closed_for_unexpected_payload(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "invalid"):
            keycloak_sync._domain_hostnames({"hostnames": "shop-a.localhost"})
        with self.assertRaisesRegex(RuntimeError, "invalid"):
            keycloak_sync._domain_hostnames(
                {"hostnames": [], "tenant_id": "not-allowed"}
            )

    def test_synchronizer_updates_admin_and_storefront_clients(self) -> None:
        environment = {
            "KEYCLOAK_INTERNAL_URL": "http://keycloak:8080",
            "CONTROL_PLANE_INTERNAL_URL": "http://platform-control:8000",
            "KEYCLOAK_REALM": "test-realm",
            "TENANT_CONTEXT_BROKER_TOKEN": "broker-secret",
            "KEYCLOAK_ADMIN_USERNAME": "test-admin",
            "KEYCLOAK_ADMIN_PASSWORD": "admin-secret",
            "KEYCLOAK_TENANT_ADMIN_CLIENT_ID": "tenant-admin-client",
            "KEYCLOAK_TENANT_ADMIN_AUDIENCES": "identity-api,catalogue-api",
            "TENANT_ADMIN_ORIGIN_TEMPLATE": "http://{hostname}:3001",
            "TENANT_ADMIN_BOOTSTRAP_ORIGINS": "http://localhost:3001",
            "KEYCLOAK_STOREFRONT_CLIENT_ID": "storefront-client",
            "KEYCLOAK_STOREFRONT_AUDIENCES": "identity-api,cart-api",
            "STOREFRONT_ORIGIN_TEMPLATE": "http://{hostname}:3002",
            "STOREFRONT_BOOTSTRAP_ORIGINS": "http://localhost:3002",
        }
        updates: dict[str, dict[str, object]] = {}
        mapper_audiences: set[str] = set()
        deleted_mappers: set[str] = set()

        def fake_json_request(
            url: str,
            *,
            method: str = "GET",
            headers: dict[str, str] | None = None,
            body: object | None = None,
        ):
            self.assertIn(
                headers,
                (
                    {"Authorization": "Bearer broker-secret"},
                    {"Authorization": "Bearer admin-token"},
                ),
            )
            if url.endswith("/_internal/tenant-admin-domains"):
                return {"hostnames": ["admin.shop-a.localhost", "admin.shop-b.localhost"]}
            if url.endswith("/_internal/storefront-domains"):
                return {"hostnames": ["shop-a.localhost", "shop-b.localhost"]}
            if "clients?clientId=tenant-admin-client" in url:
                return [{"id": "admin-client-id"}]
            if "clients?clientId=storefront-client" in url:
                return [{"id": "storefront-client-id"}]
            if url.endswith("/admin-client-id") and method == "GET":
                return {"clientId": "tenant-admin-client"}
            if url.endswith("/storefront-client-id") and method == "GET":
                return {"clientId": "storefront-client"}
            if url.endswith("/protocol-mappers/models") and method == "GET":
                return [{"id": "obsolete-mapper", "name": "tenant-id"}]
            if method == "PUT":
                if not isinstance(body, dict):
                    raise AssertionError("Expected Keycloak client body")
                updates[url] = body
                return None
            if method == "POST":
                if not isinstance(body, dict) or not isinstance(body.get("config"), dict):
                    raise AssertionError("Expected Keycloak mapper body")
                mapper_audiences.add(str(body["config"]["included.custom.audience"]))
                return None
            if method == "DELETE":
                deleted_mappers.add(url)
                return None
            raise AssertionError(f"Unexpected request: {method} {url}")

        with (
            patch.dict(os.environ, environment, clear=True),
            patch.object(keycloak_sync, "_json_request", side_effect=fake_json_request),
            patch.object(keycloak_sync, "_admin_token", return_value="admin-token"),
        ):
            result = keycloak_sync.synchronize()

        self.assertEqual(result, {"tenant admin": 2, "storefront": 2})
        admin = next(value for key, value in updates.items() if key.endswith("admin-client-id"))
        storefront = next(
            value for key, value in updates.items() if key.endswith("storefront-client-id")
        )
        self.assertEqual(
            admin["webOrigins"],
            [
                "http://admin.shop-a.localhost:3001",
                "http://admin.shop-b.localhost:3001",
                "http://localhost:3001",
            ],
        )
        self.assertEqual(
            storefront["redirectUris"],
            [
                "http://localhost:3002/*",
                "http://shop-a.localhost:3002/*",
                "http://shop-b.localhost:3002/*",
            ],
        )
        self.assertEqual(mapper_audiences, {"identity-api", "catalogue-api", "cart-api"})
        self.assertEqual(len(deleted_mappers), 2)


if __name__ == "__main__":
    unittest.main()
