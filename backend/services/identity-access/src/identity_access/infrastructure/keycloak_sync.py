import json
import os
import time
from dataclasses import dataclass
from string import Formatter
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class ClientSyncConfiguration:
    label: str
    client_id: str
    domains_endpoint: str
    origin_template: str
    bootstrap_origins: frozenset[str]
    audiences: frozenset[str]


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def _csv(name: str) -> frozenset[str]:
    return frozenset(value.strip() for value in os.getenv(name, "").split(",") if value.strip())


def _json_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: object | None = None,
):
    encoded = None if body is None else json.dumps(body).encode("utf-8")
    request = Request(url, data=encoded, method=method, headers=headers or {})
    if encoded is not None:
        request.add_header("Content-Type", "application/json")
    with urlopen(request, timeout=10) as response:
        raw = response.read()
        return json.loads(raw) if raw else None


def _admin_token(base_url: str, username: str, password: str) -> str:
    payload = urlencode(
        {
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": username,
            "password": password,
        }
    ).encode("utf-8")
    request = Request(
        f"{base_url}/realms/master/protocol/openid-connect/token",
        data=payload,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urlopen(request, timeout=10) as response:
        return json.loads(response.read())["access_token"]


def _validate_origin(origin: str, *, expected_hostname: str | None = None) -> str:
    normalized = origin.strip().rstrip("/")
    parsed = urlsplit(normalized)
    try:
        parsed.port
    except ValueError as exc:
        raise RuntimeError("Keycloak origin contains an invalid port") from exc
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or "*" in parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError("Keycloak origin must be an exact HTTP(S) origin")
    if expected_hostname is not None and parsed.hostname.lower() != expected_hostname.lower():
        raise RuntimeError("Origin template changed the verified hostname")
    return normalized


def _origin(template: str, hostname: str) -> str:
    fields = {field for _, field, _, _ in Formatter().parse(template) if field}
    if fields != {"hostname"}:
        raise RuntimeError("Origin template must contain only {hostname}")
    return _validate_origin(template.format(hostname=hostname), expected_hostname=hostname)


def _domain_hostnames(payload: object) -> tuple[str, ...]:
    if not isinstance(payload, dict) or set(payload) != {"hostnames"}:
        raise RuntimeError("Control Plane domain response is invalid")
    hostnames = payload["hostnames"]
    if not isinstance(hostnames, list) or not all(
        isinstance(item, str) and item for item in hostnames
    ):
        raise RuntimeError("Control Plane domain response is invalid")
    return tuple(hostnames)


def _configuration(prefix: str, label: str, endpoint: str) -> ClientSyncConfiguration:
    return ClientSyncConfiguration(
        label=label,
        client_id=_required(f"KEYCLOAK_{prefix}_CLIENT_ID"),
        domains_endpoint=endpoint,
        origin_template=_required(f"{prefix}_ORIGIN_TEMPLATE"),
        bootstrap_origins=frozenset(
            _validate_origin(origin) for origin in _csv(f"{prefix}_BOOTSTRAP_ORIGINS")
        ),
        audiences=_csv(f"KEYCLOAK_{prefix}_AUDIENCES"),
    )


def _sync_client(
    keycloak_url: str,
    realm: str,
    headers: dict[str, str],
    configuration: ClientSyncConfiguration,
    hostnames: tuple[str, ...],
) -> int:
    clients = _json_request(
        f"{keycloak_url}/admin/realms/{realm}/clients?"
        f"{urlencode({'clientId': configuration.client_id})}",
        headers=headers,
    )
    if not isinstance(clients, list) or len(clients) != 1 or "id" not in clients[0]:
        raise RuntimeError(f"{configuration.label} Keycloak client was not found uniquely")
    client_uuid = clients[0]["id"]
    client_url = f"{keycloak_url}/admin/realms/{realm}/clients/{client_uuid}"
    client = _json_request(client_url, headers=headers)
    if not isinstance(client, dict):
        raise RuntimeError(f"{configuration.label} Keycloak client response is invalid")

    configured_origins = {
        _origin(configuration.origin_template, hostname) for hostname in hostnames
    }
    origins = sorted(configured_origins | configuration.bootstrap_origins)
    client["redirectUris"] = [f"{origin}/*" for origin in origins]
    client["webOrigins"] = origins
    _json_request(client_url, method="PUT", headers=headers, body=client)

    mappers_url = f"{client_url}/protocol-mappers/models"
    mappers = _json_request(mappers_url, headers=headers)
    if not isinstance(mappers, list):
        raise RuntimeError(f"{configuration.label} protocol mapper response is invalid")
    mapper_names = {mapper.get("name") for mapper in mappers}
    for audience in sorted(configuration.audiences):
        mapper_name = f"{audience}-audience"
        if mapper_name not in mapper_names:
            _json_request(
                mappers_url,
                method="POST",
                headers=headers,
                body={
                    "name": mapper_name,
                    "protocol": "openid-connect",
                    "protocolMapper": "oidc-audience-mapper",
                    "config": {
                        "included.custom.audience": audience,
                        "access.token.claim": "true",
                        "id.token.claim": "false",
                    },
                },
            )
    for mapper in mappers:
        if mapper.get("name") == "tenant-id" and mapper.get("id"):
            _json_request(
                f"{mappers_url}/{mapper['id']}",
                method="DELETE",
                headers=headers,
            )
    return len(configured_origins)


def synchronize() -> dict[str, int]:
    keycloak_url = _required("KEYCLOAK_INTERNAL_URL").rstrip("/")
    control_url = _required("CONTROL_PLANE_INTERNAL_URL").rstrip("/")
    realm = _required("KEYCLOAK_REALM")
    broker = _required("TENANT_CONTEXT_BROKER_TOKEN")
    username = _required("KEYCLOAK_ADMIN_USERNAME")
    password = _required("KEYCLOAK_ADMIN_PASSWORD")
    configurations = (
        _configuration("TENANT_ADMIN", "tenant admin", "/_internal/tenant-admin-domains"),
        _configuration("STOREFRONT", "storefront", "/_internal/storefront-domains"),
    )

    domain_headers = {"Authorization": f"Bearer {broker}"}
    domains = {
        configuration.label: _domain_hostnames(
            _json_request(f"{control_url}{configuration.domains_endpoint}", headers=domain_headers)
        )
        for configuration in configurations
    }
    token = _admin_token(keycloak_url, username, password)
    keycloak_headers = {"Authorization": f"Bearer {token}"}
    return {
        configuration.label: _sync_client(
            keycloak_url,
            realm,
            keycloak_headers,
            configuration,
            domains[configuration.label],
        )
        for configuration in configurations
    }


def main() -> None:
    interval = int(os.getenv("KEYCLOAK_SYNC_INTERVAL_SECONDS", "15"))
    while True:
        try:
            counts = synchronize()
            summary = ", ".join(f"{label}={count}" for label, count in sorted(counts.items()))
            print(f"Keycloak redirects synchronized: {summary}")
        except (HTTPError, URLError, KeyError, RuntimeError, TypeError, ValueError) as exc:
            print(f"Keycloak redirect synchronization deferred: {type(exc).__name__}")
        time.sleep(max(interval, 5))


if __name__ == "__main__":
    main()
