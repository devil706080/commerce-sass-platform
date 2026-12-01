import os
from dataclasses import dataclass, replace
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_url: str | None = None
    schema_name: str = "pricing"
    oidc_issuer: str = ""
    oidc_audience: str = "pricing-api"
    oidc_jwks_url: str = ""
    tenant_context_signing_secret: str = ""
    provisioned_secrets_dir: Path = Path("/var/lib/platform-secrets")
    db_host: str = "postgres"
    db_port: int = 5432
    quote_ttl_seconds: int = 300

    def with_database(self, database_url: str, schema_name: str) -> Settings:
        return replace(self, database_url=database_url, schema_name=schema_name)


def load_settings() -> Settings:
    quote_ttl_seconds = int(os.getenv("PRICING_QUOTE_TTL_SECONDS", "300"))
    if quote_ttl_seconds < 30 or quote_ttl_seconds > 3600:
        raise RuntimeError("PRICING_QUOTE_TTL_SECONDS must be between 30 and 3600")
    return Settings(
        schema_name=os.getenv("PRICING_SCHEMA", "pricing"),
        oidc_issuer=os.getenv("PRICING_OIDC_ISSUER", ""),
        oidc_audience=os.getenv("PRICING_OIDC_AUDIENCE", "pricing-api"),
        oidc_jwks_url=os.getenv("PRICING_OIDC_JWKS_URL", ""),
        tenant_context_signing_secret=os.getenv("TENANT_CONTEXT_SIGNING_SECRET", ""),
        provisioned_secrets_dir=Path(
            os.getenv("PROVISIONED_SECRETS_DIR", "/var/lib/platform-secrets")
        ),
        db_host=os.getenv("PRICING_DB_HOST", "postgres"),
        db_port=int(os.getenv("PRICING_DB_PORT", "5432")),
        quote_ttl_seconds=quote_ttl_seconds,
    )
