from dataclasses import dataclass
from uuid import UUID

import jwt


@dataclass(frozen=True)
class Tenant:
    id: UUID
    secret_file: str

    @property
    def database(self) -> str:
        return f"t_{self.id.hex}"

    def role(self, suffix: str) -> str:
        return f"{self.database}_notifications_{suffix}"


def verify_context(
    token: str, key: str, host: str | None = None, *, channel: str = "storefront"
) -> Tenant:
    if len(key) < 32:
        raise ValueError("Missing signing key")
    claims = jwt.decode(
        token,
        key,
        algorithms=["HS256"],
        audience="notifications-api",
        issuer="platform-control-plane",
        options={
            "require": [
                "iat",
                "exp",
                "tenant_id",
                "hostname",
                "channel",
                "database_name",
                "schema_name",
                "runtime_role",
                "secret_reference",
            ]
        },
    )
    reference = claims["secret_reference"]
    file_id = UUID(reference.removeprefix("local-volume://").removesuffix(".json"))
    tenant = Tenant(UUID(claims["tenant_id"]), f"{file_id}.json")
    if (
        claims["channel"] != channel
        or not isinstance(claims["hostname"], str)
        or not claims["hostname"].strip()
        or (host is not None and claims["hostname"] != host)
        or claims["schema_name"] != "notifications"
        or claims["database_name"] != tenant.database
        or claims["runtime_role"] != tenant.role("rt")
        or reference != f"local-volume://{tenant.secret_file}"
    ):
        raise ValueError("Invalid tenant binding")
    return tenant
