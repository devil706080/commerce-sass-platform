import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit
from uuid import uuid4

import jwt
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from pricing_promotions.config.settings import Settings
from pricing_promotions.dependencies.tenant import (
    TenantRequestContext,
    require_admin_context,
    require_storefront_context,
)

SIGNING_SECRET = "test-only-pricing-context-secret-at-least-32-bytes"


def context_token(
    *,
    tenant_id: str,
    database_name: str,
    secret_reference: str,
    channel: str,
    audience: str = "pricing-api",
    signing_secret: str = SIGNING_SECRET,
) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "iss": "platform-control-plane",
            "aud": audience,
            "iat": now,
            "exp": now + timedelta(minutes=1),
            "tenant_id": tenant_id,
            "hostname": "synthetic.localhost",
            "channel": channel,
            "database_name": database_name,
            "schema_name": "pricing",
            "runtime_role": f"{database_name}_pricing_rt",
            "secret_reference": secret_reference,
        },
        signing_secret,
        algorithm="HS256",
    )


def boundary_app(secret_directory: Path) -> FastAPI:
    app = FastAPI()
    app.state.settings = Settings(
        tenant_context_signing_secret=SIGNING_SECRET,
        provisioned_secrets_dir=secret_directory,
    )

    @app.get("/admin")
    def admin(context: Annotated[TenantRequestContext, Depends(require_admin_context)]):
        database = urlsplit(context.settings.database_url or "").path.lstrip("/")
        return {"tenant_id": context.tenant_id, "database": database}

    @app.get("/storefront")
    def storefront(context: Annotated[TenantRequestContext, Depends(require_storefront_context)]):
        database = urlsplit(context.settings.database_url or "").path.lstrip("/")
        return {"tenant_id": context.tenant_id, "database": database}

    return app


def write_secret(directory: Path, filename: str) -> None:
    (directory / filename).write_text(json.dumps({"runtime_password": "not-printed"}))


def test_context_requires_correct_audience_signature_and_channel(tmp_path: Path) -> None:
    write_secret(tmp_path, "tenant-a.json")
    tenant_id = str(uuid4())
    base = {
        "tenant_id": tenant_id,
        "database_name": "tenant_a",
        "secret_reference": "local-volume://tenant-a.json",
        "channel": "storefront",
    }
    with TestClient(boundary_app(tmp_path)) as client:
        assert client.get("/storefront").status_code == 404
        assert (
            client.get(
                "/storefront",
                headers={"X-Tenant-Context": context_token(**base, audience="catalogue-api")},
            ).status_code
            == 401
        )
        assert (
            client.get(
                "/storefront",
                headers={
                    "X-Tenant-Context": context_token(
                        **base,
                        signing_secret="different-test-secret-at-least-32-bytes",
                    )
                },
            ).status_code
            == 401
        )
        assert (
            client.get(
                "/admin",
                headers={"X-Tenant-Context": context_token(**base)},
            ).status_code
            == 403
        )


def test_signed_contexts_route_to_separate_tenant_databases(tmp_path: Path) -> None:
    write_secret(tmp_path, "tenant-a.json")
    write_secret(tmp_path, "tenant-b.json")
    tenant_a = str(uuid4())
    tenant_b = str(uuid4())
    with TestClient(boundary_app(tmp_path)) as client:
        response_a = client.get(
            "/storefront",
            headers={
                "X-Tenant-Context": context_token(
                    tenant_id=tenant_a,
                    database_name="tenant_a",
                    secret_reference="local-volume://tenant-a.json",
                    channel="storefront",
                )
            },
        )
        response_b = client.get(
            "/storefront",
            headers={
                "X-Tenant-Context": context_token(
                    tenant_id=tenant_b,
                    database_name="tenant_b",
                    secret_reference="local-volume://tenant-b.json",
                    channel="storefront",
                )
            },
        )
    assert response_a.json()["tenant_id"] == tenant_a
    assert response_a.json()["database"] == "tenant_a"
    assert response_b.json()["tenant_id"] == tenant_b
    assert response_b.json()["database"] == "tenant_b"
    assert response_a.json()["database"] != response_b.json()["database"]
