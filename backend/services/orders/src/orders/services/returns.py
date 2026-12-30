import os

import httpx

from orders.repositories.postgres import OrderRepository, PurchaseConflict, connect


TRANSITIONS = {
    "REQUESTED": {"APPROVED", "REJECTED"},
    "APPROVED": {"PICKED_UP"},
    "PICKED_UP": {"RECEIVED"},
    "RECEIVED": {"INSPECTED"},
}


def verify_general(host, authorization, product_id, sku):
    if not host or not product_id or not authorization:
        raise PurchaseConflict("Product cannot be verified. Hold this item.")
    control = os.environ["CONTROL_PLANE_INTERNAL_URL"].rstrip("/")
    catalogue = os.environ["CATALOGUE_API_INTERNAL_URL"].rstrip("/")
    broker = os.environ["TENANT_CONTEXT_BROKER_TOKEN"]
    with httpx.Client(timeout=3) as client:
        issued = client.post(
            f"{control}/_internal/tenant-context",
            params={"service_key": "catalogue_fixture", "channel": "tenant_admin"},
            headers={"Authorization": f"Bearer {broker}", "X-Forwarded-Host": host},
        )
        issued.raise_for_status()
        response = client.get(
            f"{catalogue}/api/v1/products/{product_id}",
            headers={"Authorization": authorization, "X-Tenant-Context": issued.json()["token"]},
        )
        response.raise_for_status()
        product = response.json()
    if (not isinstance(product, dict) or product.get("id") != str(product_id)
            or product.get("sku") != sku or product.get("product_type") != "general"
            or product.get("prescription_required") is not False
            or any(not str(product.get(field) or "").strip() for field in ("manufacturer", "pack_size"))):
        raise PurchaseConflict("Only verified general products qualify. Hold this item.")


def update_return(access, order_id, change, staff_id, host=None, authorization=None):
    if change.stage in {"COMPLETED", "REFUND_REQUESTED"}:
        return complete_return(access, order_id, change, staff_id, host, authorization)
    settings, schema, _ = access
    if change.disposition == "RESTOCK":
        # Read the immutable purchase reference before calling Catalogue without a row lock.
        with connect(settings) as db:
            ref = OrderRepository(db, schema).execute(
                "SELECT product_id FROM {schema}.customer_requests WHERE order_id=%s AND sku=%s "
                "AND kind IN ('return','replacement')", (order_id, change.sku),
            ).fetchone()
        if not ref:
            raise LookupError("Return request not found")
        verify_general(host, authorization, ref["product_id"], change.sku)
    with connect(settings) as db:
        repo = OrderRepository(db, schema)
        current = repo.lock_return(order_id, change.sku)
        if not current:
            raise LookupError("Return request not found")
        if (current["stage"], current["disposition"], current["reason"]) == (
            change.stage, change.disposition, change.reason
        ):
            return
        if change.stage not in TRANSITIONS.get(current["stage"], ()):
            raise PurchaseConflict("Request has changed. Refresh orders before continuing.")
        repo.record_return(order_id, current["kind"], change, staff_id)


class StockShortage(Exception):
    pass


def apply_inventory(tenant, host, checkout_id, line, replace, restock, refund=False, replacement_shipment=False):
    control = os.environ["CONTROL_PLANE_INTERNAL_URL"].rstrip("/")
    inventory = os.environ["INVENTORY_API_INTERNAL_URL"].rstrip("/")
    broker = os.environ["TENANT_CONTEXT_BROKER_TOKEN"]
    with httpx.Client(timeout=4) as client:
        issued = client.post(
            f"{control}/_internal/tenant-context",
            params={"service_key": "inventory_fixture", "channel": "tenant_admin"},
            headers={"Authorization": f"Bearer {broker}", "X-Forwarded-Host": host},
        )
        issued.raise_for_status()
        result = client.post(
            f"{inventory}/api/v1/internal/tenants/{tenant}/checkouts/{checkout_id}/returns",
            headers={"X-Tenant-Context": issued.json()["token"],
                     "X-Returns-Token": os.environ["INVENTORY_RETURNS_TOKEN"]},
            json={"sku": line["sku"], "product_id": line["product_id"], "quantity": line["quantity"],
                  "replace": replace, "restock": restock, "refund": refund,
                  "replacement_shipment": replacement_shipment},
        )
        if result.status_code == 409:
            if replace and result.json().get("detail") == "REPLACEMENT_OUT_OF_STOCK":
                raise StockShortage
            raise PurchaseConflict("Check available replacement stock and original batch eligibility before retrying.")
        result.raise_for_status()
        if result.status_code != 204:
            raise ValueError("Stock update unconfirmed")


def complete_return(access, order_id, change, staff_id, host, authorization):
    settings, schema, tenant = access
    with connect(settings) as db:
        repo = OrderRepository(db, schema)
        current = repo.lock_return(order_id, change.sku)
        if not current:
            raise LookupError("Return request not found")
        if current["stage"] in {"COMPLETED", "REFUND_REQUESTED"}:
            if change.stage != current["stage"]:
                raise PurchaseConflict("Resolution already recorded. Refresh orders.")
            return current["stage"]
        refund = change.stage == "REFUND_REQUESTED"
        if refund and (current["stage"] != "WAITING_STOCK" or current["kind"] != "replacement"):
            raise PurchaseConflict("Refund conversion requires a replacement waiting for stock.")
        if current["stage"] not in {"INSPECTED", "WAITING_STOCK"}:
            raise PurchaseConflict("Inspect the returned item first.")
        replace = current["kind"] == "replacement" and not refund
        restock = current["disposition"] == "RESTOCK"
        if replace or restock or refund:
            checkout, snapshot, line = repo.return_line(order_id, change.sku)

    # Inventory serializes refund conversion and replacement on the same original line.
    if restock:
        verify_general(host, authorization, line["product_id"], line["sku"])
    target = change.stage
    if replace or restock or refund:
        try:
            apply_inventory(tenant, host, checkout, line, replace, restock, refund)
        except StockShortage:
            target = "WAITING_STOCK"

    with connect(settings) as db:
        repo = OrderRepository(db, schema)
        locked = repo.lock_return(order_id, change.sku)
        if locked["stage"] in {"COMPLETED", "REFUND_REQUESTED", target}:
            return locked["stage"]
        child = None
        if replace and target == "COMPLETED":
            child = repo.create_replacement(order_id, snapshot, line, tenant)
        completed = change.model_copy(update={"stage": target, "disposition": current["disposition"]})
        repo.record_return(order_id, current["kind"], completed, staff_id, child)
        return target
