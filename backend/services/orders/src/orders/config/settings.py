import os
from pathlib import Path


def checkout_token() -> str | None:
    return os.getenv("ORDERS_CHECKOUT_TOKEN")


def tenant_signing_key() -> str | None:
    return os.getenv("TENANT_CONTEXT_SIGNING_SECRET")


def secrets_directory() -> Path:
    return Path(os.getenv("PROVISIONED_SECRETS_DIR", "/var/lib/platform-secrets"))


def database_address() -> dict:
    return {
        "host": os.getenv("ORDERS_DB_HOST", "postgres"),
        "port": os.getenv("ORDERS_DB_PORT", "5432"),
    }


def relay_setting(key: str, minimum: int = 1) -> str:
    value = os.environ[key]
    if len(value) < minimum:
        raise ValueError(f"Missing or invalid {key}")
    return value.rstrip("/") if key.endswith("_URL") else value
