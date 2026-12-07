import os
from dataclasses import dataclass, replace
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_url: str | None = None
    schema_name: str = "cart"
    oidc_issuer: str = ""
    oidc_audience: str = "cart-api"
    oidc_jwks_url: str = ""
    tenant_context_signing_secret: str = ""
    provisioned_secrets_dir: Path = Path("/var/lib/platform-secrets")
    db_host: str = "postgres"
    db_port: int = 5432
    control_plane_url: str = ""
    broker_token: str = ""
    identity_url: str = ""
    catalogue_url: str = ""
    pricing_url: str = ""
    inventory_url: str = ""

    def with_database(self, database_url: str, schema_name: str) -> "Settings":
        return replace(self, database_url=database_url, schema_name=schema_name)


def load_settings() -> Settings:
    return Settings(
        schema_name=os.getenv("CART_SCHEMA", "cart"),
        oidc_issuer=os.getenv("CART_OIDC_ISSUER", ""),
        oidc_audience=os.getenv("CART_OIDC_AUDIENCE", "cart-api"),
        oidc_jwks_url=os.getenv("CART_OIDC_JWKS_URL", ""),
        tenant_context_signing_secret=os.getenv("TENANT_CONTEXT_SIGNING_SECRET", ""),
        provisioned_secrets_dir=Path(os.getenv("PROVISIONED_SECRETS_DIR", "/var/lib/platform-secrets")),
        db_host=os.getenv("CART_DB_HOST", "postgres"),
        db_port=int(os.getenv("CART_DB_PORT", "5432")),
        control_plane_url=os.getenv("CONTROL_PLANE_INTERNAL_URL", "").rstrip("/"),
        broker_token=os.getenv("TENANT_CONTEXT_BROKER_TOKEN", ""),
        identity_url=os.getenv("IDENTITY_API_INTERNAL_URL", "").rstrip("/"),
        catalogue_url=os.getenv("CATALOGUE_API_INTERNAL_URL", "").rstrip("/"),
        pricing_url=os.getenv("PRICING_API_INTERNAL_URL", "").rstrip("/"),
        inventory_url=os.getenv("INVENTORY_API_INTERNAL_URL", "").rstrip("/"),
    )
