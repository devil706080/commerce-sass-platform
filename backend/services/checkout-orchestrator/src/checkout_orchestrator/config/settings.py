from typing import Literal
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    tenant_context_signing_secret: SecretStr = Field(min_length=32)
    tenant_context_broker_token: SecretStr = Field(min_length=32)
    checkout_oidc_issuer: str = Field(min_length=1)
    checkout_oidc_jwks_url: AnyHttpUrl
    checkout_oidc_audience: str = "checkout-api"
    control_plane_internal_url: AnyHttpUrl
    identity_api_internal_url: AnyHttpUrl | None = None
    cart_api_internal_url: AnyHttpUrl
    pricing_api_internal_url: AnyHttpUrl
    inventory_api_internal_url: AnyHttpUrl | None = None
    orders_api_internal_url: AnyHttpUrl | None = None
    checkout_tax_mode: Literal["included"] | None = None
    checkout_cod_tenant_ids: frozenset[UUID] = frozenset()
    orders_checkout_token: SecretStr | None = None
    checkout_db_host: str = "postgres"
    checkout_db_port: int = Field(default=5432, ge=1, le=65535)
    provisioned_secrets_dir: Path = Path("/var/lib/platform-secrets")


@lru_cache(maxsize=1)
def settings() -> Settings:
    return Settings()
