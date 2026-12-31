import httpx

from notifications.config.settings import required
from notifications.core.security import verify_context


class Directory:
    def __init__(self):
        self.client = httpx.Client(
            base_url=required("CONTROL_PLANE_INTERNAL_URL").rstrip("/"),
            headers={"Authorization": "Bearer " + required("TENANT_CONTEXT_BROKER_TOKEN", 32)},
            timeout=4,
            trust_env=False,
            follow_redirects=False,
        )

    def hosts(self):
        result = self.client.get("/_internal/storefront-domains")
        return result.raise_for_status().json()["hostnames"]

    def resolve(self, host):
        result = self.client.post(
            "/_internal/tenant-context",
            params={"service_key": "notifications", "channel": "storefront"},
            headers={"X-Forwarded-Host": host},
        )
        token = result.raise_for_status().json()["token"]
        return verify_context(token, required("TENANT_CONTEXT_SIGNING_SECRET", 32), host)
