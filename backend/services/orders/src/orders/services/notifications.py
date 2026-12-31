from itertools import batched
from uuid import UUID

from orders.config.settings import relay_setting
from orders.core.security import SecurityError, verify_tenant
from orders.repositories.postgres import tenant_database


CUSTOMER_ONLY = {"order.packed.v1", "order.out_for_delivery.v1", "order.delivered.v1"}


def envelopes(tenant, rows, recipients):
    if recipients["tenant_id"] != tenant:
        raise SecurityError("Recipient tenant mismatch")
    for row in rows:
        customer = recipients["customers"].get(row["subject"])
        targets = [] if row["event_type"] in CUSTOMER_ONLY else [("staff", value) for value in recipients["staff"]]
        if customer:
            targets.append(("customer", customer))
        for audience, recipient in targets:
            yield {
                "tenant_id": tenant, "event_id": str(row["id"]),
                "event_type": row["event_type"], "occurred_at": row["created_at"].isoformat(),
                "aggregate_id": str(row["order_id"]), "correlation_id": str(row["order_id"]),
                "causation_id": str(row["id"]), "audience": audience,
                "recipient_id": str(UUID(recipient)),
            }


class NotificationClient:
    def __init__(self, client):
        self.client = client
        self.control = relay_setting("CONTROL_PLANE_INTERNAL_URL")
        self.identity = relay_setting("IDENTITY_API_INTERNAL_URL")
        self.intake = relay_setting("NOTIFICATIONS_API_INTERNAL_URL")
        self.broker = "Bearer " + relay_setting("TENANT_CONTEXT_BROKER_TOKEN")
        self.checkout = "Bearer " + relay_setting("ORDERS_CHECKOUT_TOKEN")
        self.lookup = "Bearer " + relay_setting("NOTIFICATIONS_LOOKUP_TOKEN", 32)
        self.producer = "Bearer " + relay_setting("NOTIFICATIONS_ORDERS_TOKEN", 32)

    def hosts(self):
        result = self.client.get(self.control + "/_internal/storefront-domains",
                                 headers={"Authorization": self.broker})
        return result.raise_for_status().json()["hostnames"]

    def context(self, host, service):
        orders = service == "orders"
        result = self.client.post(
            self.control + "/_internal/tenant-context",
            params={"service_key": service, "channel": "checkout" if orders else "storefront"},
            headers={"Authorization": self.checkout if orders else self.broker, "X-Forwarded-Host": host},
        )
        return result.raise_for_status().json()["token"]

    def resolve(self, host):
        claims, tenant = verify_tenant(self.context(host, "orders"), "checkout")
        name = "t_" + UUID(tenant).hex
        if (claims["hostname"] != host or claims["schema_name"] != "orders"
                or claims["database_name"] != name or claims["runtime_role"] != name + "_orders_rt"):
            raise SecurityError("Invalid Orders binding")
        return tenant, tenant_database(claims)

    def recipients(self, host, subjects):
        result = self.client.post(
            self.identity + "/_internal/v1/notification-recipients", json=subjects,
            headers={"Authorization": self.lookup, "X-Tenant-Context": self.context(host, "identity_access")},
        )
        return result.raise_for_status().json()

    def send(self, host, tenant, rows):
        subjects = list(dict.fromkeys(row["subject"] for row in rows))
        recipients = self.recipients(host, subjects)
        headers = {"Authorization": self.producer, "X-Tenant-Context": self.context(host, "notifications")}
        for batch in batched(envelopes(tenant, rows, recipients), 100):
            response = self.client.post(self.intake + "/_internal/v1/events", json=batch, headers=headers)
            if response.status_code != 202 or response.json().get("accepted") is not True:
                raise RuntimeError("Notification batch rejected")
