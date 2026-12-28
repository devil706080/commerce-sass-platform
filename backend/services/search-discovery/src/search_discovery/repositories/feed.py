import json
import os
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from search_discovery.config.settings import signing_key
from search_discovery.core.security import Tenant, verify_context
from search_discovery.domain import ChangePage


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Feed:
    def __init__(self):
        self.control = os.environ["CONTROL_PLANE_INTERNAL_URL"].rstrip("/")
        self.catalogue = os.environ["CATALOGUE_API_INTERNAL_URL"].rstrip("/")
        self.broker = os.environ["TENANT_CONTEXT_BROKER_TOKEN"]
        self.key = os.environ["CATALOGUE_SEARCH_FEED_TOKEN"]
        if not self.broker or len(self.key) < 32:
            raise ValueError("Missing synchronization credentials")
        self.http = build_opener(ProxyHandler({}), NoRedirect())

    def request(self, url, token, headers=None, method="GET"):
        request = Request(url, method=method, headers={
            "Authorization": f"Bearer {token}", **(headers or {}),
        })
        with self.http.open(request, timeout=5) as response:
            data = response.read(8_388_609)
            if len(data) > 8_388_608:
                raise ValueError("Oversized response")
            return data

    def hosts(self) -> list[str]:
        hosts = json.loads(self.request(
            f"{self.control}/_internal/storefront-domains", self.broker
        ))["hostnames"]
        if not isinstance(hosts, list) or not all(isinstance(h, str) for h in hosts):
            raise ValueError("Invalid discovery response")
        return hosts

    def context(self, host: str, service: str) -> str:
        return json.loads(self.request(
            f"{self.control}/_internal/tenant-context?service_key={service}&channel=storefront",
            self.broker, {"X-Forwarded-Host": host}, "POST",
        ))["token"]

    def tenant(self, host: str) -> Tenant:
        return verify_context(self.context(host, "search"), signing_key(), host)

    def page(self, host: str, after: int) -> ChangePage:
        return ChangePage.model_validate_json(self.request(
            f"{self.catalogue}/_internal/v1/search/changes?after={after}&limit=250",
            self.key, {"X-Tenant-Context": self.context(host, "catalogue_fixture")},
        ))
