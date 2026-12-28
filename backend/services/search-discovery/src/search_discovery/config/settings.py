import os
from pathlib import Path


def database_address() -> dict:
    return {
        "host": os.environ["SEARCH_DB_HOST"],
        "port": int(os.environ["SEARCH_DB_PORT"]),
        "sslmode": os.environ["SEARCH_DB_SSLMODE"],
        "connect_timeout": 3,
    }


def secret_directory() -> Path:
    return Path(os.environ["PROVISIONED_SECRETS_DIR"])


def signing_key() -> str:
    return os.environ["TENANT_CONTEXT_SIGNING_SECRET"]


def bounded(name: str, default: int, maximum: int) -> int:
    value = int(os.getenv(name, str(default)))
    if not 1 <= value <= maximum:
        raise ValueError(f"Invalid {name}")
    return value
