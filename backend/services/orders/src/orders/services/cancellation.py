import os

import httpx

from orders.config.settings import checkout_token
from orders.repositories.postgres import OrderRepository, connect


def restore_stock(tenant, host, checkout_id, channel):
    base = os.environ["INVENTORY_API_INTERNAL_URL"].rstrip("/")
    control = os.environ["CONTROL_PLANE_INTERNAL_URL"].rstrip("/")
    broker = checkout_token() if channel == "checkout" else os.environ["TENANT_CONTEXT_BROKER_TOKEN"]
    credential = os.environ["INVENTORY_CANCELLATION_TOKEN"]
    with httpx.Client(timeout=3) as client:
        issued = client.post(
            f"{control}/_internal/tenant-context",
            params={"service_key": "inventory_fixture", "channel": channel},
            headers={"Authorization": f"Bearer {broker}", "X-Forwarded-Host": host},
        )
        issued.raise_for_status()
        result = client.post(
            f"{base}/api/v1/internal/tenants/{tenant}/checkouts/{checkout_id}/cancel",
            headers={"X-Tenant-Context": issued.json()["token"], "X-Order-Channel": channel,
                     "X-Cancellation-Token": credential},
        )
        result.raise_for_status()
        if result.status_code != 204:
            raise ValueError("Stock restoration not confirmed")


def cancel_order(access, host, order_id, reason, actor, customer=None):
    settings, schema, tenant = access
    if not host or not actor or not os.getenv("INVENTORY_CANCELLATION_TOKEN"):
        raise RuntimeError("Cancellation not configured")
    # Commit the dispatch block before any network calls. Retries resume this same intent.
    with connect(settings) as db:
        key = OrderRepository(db, schema).begin_cancel(order_id, customer, actor, reason)
    if key is not None:
        restore_stock(tenant, host, key, "checkout" if customer else "tenant_admin")
        with connect(settings) as db:
            OrderRepository(db, schema).finish_cancel(order_id, tenant)
    return {"status": "CANCELLED"}
