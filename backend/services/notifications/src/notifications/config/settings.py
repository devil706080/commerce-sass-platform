import os
from pathlib import Path


def required(key: str, minimum=1) -> str:
    value = os.environ[key]
    if len(value.strip()) < minimum:
        raise ValueError(f"Invalid {key}")
    return value


def number(key, default, maximum):
    value = int(os.getenv(key, str(default)))
    if not 1 <= value <= maximum:
        raise ValueError(f"Invalid {key}")
    return value


def database():
    return {
        "host": required("NOTIFICATIONS_DB_HOST"),
        "port": number("NOTIFICATIONS_DB_PORT", 5432, 65535),
        "sslmode": required("NOTIFICATIONS_DB_SSLMODE"),
        "connect_timeout": 3,
        "options": "-c statement_timeout=5000 -c lock_timeout=2000",
    }


def credentials():
    return Path(required("PROVISIONED_SECRETS_DIR"))
