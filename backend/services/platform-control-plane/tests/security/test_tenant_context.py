from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from platform_control_plane.api.routes.tenant_context import router
from platform_control_plane.api.dependencies import get_session

BROKER_TOKEN = "test-only-broker-token"
SIGNING_SECRET = "test-only-signing-secret-at-least-32-bytes"
MEDIA_TENANT_IDS = {"tenant-a.localhost": uuid4(), "tenant-b.localhost": uuid4()}


class Result:
    def __init__(self, row):
        self.row = row

    def mappings(self):
        return self

    def one_or_none(self):
        return self.row

    def scalars(self):
        return self

    def all(self):
        return self.row


class TenantSession:
    def execute(self, _statement, parameters=None):
        if parameters and parameters.get("service") in {"media_fixture", "search"}:
            schema = "search" if parameters["service"] == "search" else "medfx"
            statement = str(_statement)
            for required in (
                "d.verification_status='VERIFIED'",
                "t.status='ACTIVE'",
                "s.status='INFRASTRUCTURE_READY'",
                "r.migration_status='MIGRATED'",
                "r.smoke_status='PASSED'",
            ):
                assert required in statement
            hostname = parameters["hostname"]
            if parameters["purpose"] != "STOREFRONT" or hostname not in MEDIA_TENANT_IDS:
                return Result(None)
            tenant_id = MEDIA_TENANT_IDS[hostname]
            return Result(
                {
                    "tenant_id": tenant_id,
                    "hostname": hostname,
                    "database_name": f"t_{tenant_id.hex}",
                    "schema_name": schema,
                    "runtime_role": f"t_{tenant_id.hex}_{schema}_rt",
                    "secret_reference": f"local-volume://{tenant_id}.json",
                    "initial_owner_email": "private-owner@example.test",
                }
            )
        if parameters == {"purpose": "TENANT_ADMIN"}:
            return Result(["admin.tenant-a.localhost", "admin.tenant-b.localhost"])
        if parameters == {"purpose": "STOREFRONT"}:
            return Result(["tenant-a.localhost", "tenant-b.localhost"])
        allowed = {
            "hostname": "admin.tenant-a.localhost",
            "service": "catalogue_fixture",
            "purpose": "TENANT_ADMIN",
        }
        storefront = {
            "hostname": "tenant-a.localhost",
            "service": "catalogue_fixture",
            "purpose": "STOREFRONT",
        }
        storefront_cart = {
            "hostname": "tenant-a.localhost",
            "service": "cart",
            "purpose": "STOREFRONT",
        }
        admin_pricing = {
            "hostname": "admin.tenant-a.localhost",
            "service": "pricing",
            "purpose": "TENANT_ADMIN",
        }
        storefront_pricing = {
            "hostname": "tenant-a.localhost",
            "service": "pricing",
            "purpose": "STOREFRONT",
        }
        if parameters not in (
            allowed,
            storefront,
            storefront_cart,
            admin_pricing,
            storefront_pricing,
            {**storefront, "service": "inventory_fixture"},
        ):
            return Result(None)
        schema_name = "pricing" if parameters["service"] == "pricing" else "catfx"
        return Result(
            {
                "tenant_id": uuid4(),
                "hostname": parameters["hostname"],
                "database_name": "tenant_a",
                "schema_name": schema_name,
                "runtime_role": "tenant_a_catfx_rt",
                "secret_reference": "local-volume://tenant-a.json",
            }
        )


def app() -> FastAPI:
    application = FastAPI()
    application.state.settings = SimpleNamespace(
        tenant_context_broker_token=SecretStr(BROKER_TOKEN),
        tenant_context_signing_secret=SecretStr(SIGNING_SECRET),
    )
    application.include_router(router)
    application.dependency_overrides[get_session] = lambda: TenantSession()
    return application


def test_unknown_hostname_cannot_receive_another_tenant_context():
    with TestClient(app()) as client:
        response = client.post(
            "/_internal/tenant-context?service_key=catalogue_fixture",
            headers={
                "Authorization": f"Bearer {BROKER_TOKEN}",
                "X-Forwarded-Host": "admin.tenant-b.localhost:3001",
            },
        )
    assert response.status_code == 404


def test_context_is_service_scoped_and_contains_no_password():
    with TestClient(app()) as client:
        response = client.post(
            "/_internal/tenant-context?service_key=catalogue_fixture",
            headers={
                "Authorization": f"Bearer {BROKER_TOKEN}",
                "X-Forwarded-Host": "admin.tenant-a.localhost:3001",
            },
        )
    assert response.status_code == 200
    claims = jwt.decode(
        response.json()["token"],
        SIGNING_SECRET,
        algorithms=["HS256"],
        audience="catalogue-api",
        issuer="platform-control-plane",
    )
    assert claims["database_name"] == "tenant_a"
    assert claims["channel"] == "tenant_admin"
    assert "password" not in claims


def test_storefront_context_is_limited_to_customer_facing_services():
    headers = {
        "Authorization": f"Bearer {BROKER_TOKEN}",
        "X-Forwarded-Host": "tenant-a.localhost:3002",
    }
    with TestClient(app()) as client:
        allowed = client.post(
            "/_internal/tenant-context?service_key=catalogue_fixture&channel=storefront",
            headers=headers,
        )
        denied = client.post(
            "/_internal/tenant-context?service_key=orders&channel=storefront",
            headers=headers,
        )
        inventory = client.post(
            "/_internal/tenant-context?service_key=inventory_fixture&channel=storefront",
            headers=headers,
        )
        cart = client.post(
            "/_internal/tenant-context?service_key=cart&channel=storefront",
            headers=headers,
        )
        pricing = client.post(
            "/_internal/tenant-context?service_key=pricing&channel=storefront",
            headers=headers,
        )
    assert allowed.status_code == 200
    assert inventory.status_code == 200
    claims = jwt.decode(
        inventory.json()["token"], SIGNING_SECRET, algorithms=["HS256"],
        audience="inventory-availability-api", issuer="platform-control-plane",
    )
    assert claims["channel"] == "storefront"
    with pytest.raises(jwt.InvalidAudienceError):
        jwt.decode(inventory.json()["token"], SIGNING_SECRET, algorithms=["HS256"],
                   audience="inventory-api")
    claims = jwt.decode(
        allowed.json()["token"],
        SIGNING_SECRET,
        algorithms=["HS256"],
        audience="catalogue-api",
        issuer="platform-control-plane",
    )
    assert claims["hostname"] == "tenant-a.localhost"
    assert claims["channel"] == "storefront"
    cart_claims = jwt.decode(
        cart.json()["token"],
        SIGNING_SECRET,
        algorithms=["HS256"],
        audience="cart-api",
        issuer="platform-control-plane",
    )
    assert cart_claims["hostname"] == "tenant-a.localhost"
    pricing_claims = jwt.decode(
        pricing.json()["token"],
        SIGNING_SECRET,
        algorithms=["HS256"],
        audience="pricing-api",
        issuer="platform-control-plane",
    )
    assert pricing_claims["schema_name"] == "pricing"
    assert pricing_claims["channel"] == "storefront"
    assert denied.status_code == 403


def test_pricing_admin_context_is_audience_and_channel_scoped():
    with TestClient(app()) as client:
        response = client.post(
            "/_internal/tenant-context?service_key=pricing",
            headers={
                "Authorization": f"Bearer {BROKER_TOKEN}",
                "X-Forwarded-Host": "admin.tenant-a.localhost:3001",
            },
        )
    assert response.status_code == 200
    claims = jwt.decode(
        response.json()["token"],
        SIGNING_SECRET,
        algorithms=["HS256"],
        audience="pricing-api",
        issuer="platform-control-plane",
    )
    assert claims["schema_name"] == "pricing"
    assert claims["channel"] == "tenant_admin"
    assert "password" not in claims


def test_verified_admin_domains_are_available_only_to_internal_sync():
    with TestClient(app()) as client:
        denied = client.get("/_internal/tenant-admin-domains")
        allowed = client.get(
            "/_internal/tenant-admin-domains",
            headers={"Authorization": f"Bearer {BROKER_TOKEN}"},
        )
    assert denied.status_code == 401
    assert allowed.json() == {"hostnames": ["admin.tenant-a.localhost", "admin.tenant-b.localhost"]}


def test_verified_storefront_domains_are_available_only_to_internal_sync():
    with TestClient(app()) as client:
        denied = client.get("/_internal/storefront-domains")
        allowed = client.get(
            "/_internal/storefront-domains",
            headers={"Authorization": f"Bearer {BROKER_TOKEN}"},
        )
    assert denied.status_code == 401
    assert allowed.json() == {"hostnames": ["tenant-a.localhost", "tenant-b.localhost"]}


def test_storefront_media_contexts_remain_tenant_and_audience_scoped():
    contexts = []
    with TestClient(app()) as client:
        for hostname, tenant_id in MEDIA_TENANT_IDS.items():
            response = client.post(
                "/_internal/tenant-context?service_key=media_fixture&channel=storefront",
                headers={"Authorization": f"Bearer {BROKER_TOKEN}", "X-Forwarded-Host": hostname},
            )
            assert response.status_code == 200
            token = response.json()["token"]
            claims = jwt.decode(
                token,
                SIGNING_SECRET,
                algorithms=["HS256"],
                audience="media-api",
                issuer="platform-control-plane",
            )
            assert claims["tenant_id"] == str(tenant_id)
            assert claims["hostname"] == hostname
            assert claims["channel"] == "storefront"
            assert claims["exp"] - claims["iat"] == 60
            assert "password" not in claims and "initial_owner_email" not in claims
            with pytest.raises(jwt.InvalidAudienceError):
                jwt.decode(token, SIGNING_SECRET, algorithms=["HS256"], audience="catalogue-api")
            contexts.append(claims)
    assert contexts[0]["database_name"] != contexts[1]["database_name"]
    assert contexts[0]["secret_reference"] != contexts[1]["secret_reference"]


@pytest.mark.parametrize(
    "hostname,broker,expected",
    [
        ("tenant-a.localhost", "", 401),
        ("tenant-a.localhost", "incorrect-broker", 401),
        ("unknown.localhost", BROKER_TOKEN, 404),
        ("admin.tenant-a.localhost", BROKER_TOKEN, 404),
    ],
)
def test_storefront_media_denies_untrusted_broker_and_unmapped_hosts(hostname, broker, expected):
    with TestClient(app()) as client:
        response = client.post(
            "/_internal/tenant-context?service_key=media_fixture&channel=storefront",
            headers={"Authorization": f"Bearer {broker}", "X-Forwarded-Host": hostname},
        )
    assert response.status_code == expected


def test_search_is_storefront_only_and_bound_to_verified_tenant():
    from platform_control_plane.worker.provisioner import database_identity

    url = "/_internal/tenant-context?service_key=search&channel="
    headers = {"Authorization": f"Bearer {BROKER_TOKEN}"}
    with TestClient(app()) as client:
        assert client.post(url + "storefront").status_code == 401
        for channel in ("tenant_admin", "checkout"):
            assert client.post(url + channel, headers=headers).status_code == 403
        headers["X-Forwarded-Host"] = "unknown.localhost"
        assert client.post(url + "storefront", headers=headers).status_code == 404
        for host, tenant_id in MEDIA_TENANT_IDS.items():
            headers["X-Forwarded-Host"] = host
            result = client.post(url + "storefront", headers=headers)
            claims = jwt.decode(result.json()["token"], SIGNING_SECRET, algorithms=["HS256"],
                                issuer="platform-control-plane", audience="search-api")
            identity = database_identity(tenant_id, "search")
            assert claims["tenant_id"] == str(tenant_id)
            assert claims["runtime_role"] == identity.runtime_role
            assert claims["database_name"] == identity.database_name
            assert claims["schema_name"] == identity.schema_name
            assert "initial_owner_email" not in claims
