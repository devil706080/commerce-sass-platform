from orders.domain import OrderStatus as Status
from orders.repositories.postgres import OrderRepository, PurchaseConflict, connect
from orders.services.returns import apply_inventory, verify_general


STEPS = {
    "FAIL": (Status.OUT_FOR_DELIVERY, Status.DELIVERY_FAILED),
    "RETRY": (Status.DELIVERY_FAILED, Status.OUT_FOR_DELIVERY),
    "RETURN": (Status.DELIVERY_FAILED, Status.RTO_IN_TRANSIT),
    "RECEIVE": (Status.RTO_IN_TRANSIT, Status.RTO_RECEIVED),
    "INSPECT": (Status.RTO_RECEIVED, Status.RTO_RECEIVED),
    "COMPLETE": (Status.RTO_RECEIVED, Status.RTO_COMPLETED),
}


def process_delivery(access, order_id, change, staff_id, host, authorization):
    settings, schema, tenant = access
    action = change.action
    expected, target = STEPS[action]
    with connect(settings) as db:
        repo = OrderRepository(db, schema)
        row, history = repo.delivery_state(order_id)
        snapshot = row["snapshot"]
        method = snapshot.get("payment_method")
        if method not in {"COD", "REPLACEMENT"} or row["cash_collected_at"]:
            raise PurchaseConflict("Shipment is not eligible")
        if row["delivery_attempt"] != change.attempt:
            raise PurchaseConflict("Delivery attempt changed. Refresh orders.")
        for event in history:
            if (event["attempt"], event["action"], event["sku"]) == (change.attempt, action, change.sku or ""):
                if event["reason"] == change.reason and event["disposition"] == change.disposition:
                    return row["status"]
                raise PurchaseConflict("This decision is already recorded.")
        if row["status"] != expected:
            raise PurchaseConflict("Order status changed. Refresh orders.")
        if action == "RETRY" and change.attempt >= repo.delivery_limit():
            raise PurchaseConflict("Delivery attempt limit reached. Return the shipment.")
        if action not in {"INSPECT", "COMPLETE"}:
            repo.change_delivery(order_id, change, staff_id, target)
            return target

        lines = {line["sku"]: line for line in snapshot["lines"]}
        if not lines or len(lines) != len(snapshot["lines"]):
            raise PurchaseConflict("Order requires line reconciliation.")
        if action == "INSPECT":
            if change.sku not in lines:
                raise LookupError("Unknown order line")
            if change.disposition == "HOLD":
                repo.change_delivery(order_id, change, staff_id, target)
                return target
            restore = [lines[change.sku]]
        else:
            decisions = {e["sku"]: e["disposition"] for e in history if e["action"] == "INSPECT"}
            if decisions.keys() != lines.keys():
                raise PurchaseConflict("Inspect every item before completing the return.")
            restore = [line for sku, line in lines.items() if decisions[sku] == "RESTOCK"]
            if restore:
                original = snapshot.get("replacement_for") if method == "REPLACEMENT" else order_id
                checkout, _, _ = repo.return_line(original, restore[0]["sku"])

    # Never hold the order lock across network calls. Inventory deduplicates by shipment and SKU.
    for line in restore:
        verify_general(host, authorization, line["product_id"], line["sku"])
    if action == "COMPLETE":
        for line in restore:
            apply_inventory(tenant, host, checkout, line, False, True,
                            replacement_shipment=method == "REPLACEMENT")

    with connect(settings) as db:
        repo = OrderRepository(db, schema)
        row, history = repo.delivery_state(order_id)
        if row["status"] == Status.RTO_COMPLETED:
            return row["status"]
        if row["status"] != expected:
            raise PurchaseConflict("Shipment changed. Refresh orders.")
        if action == "INSPECT" and any(e["sku"] == change.sku for e in history):
            raise PurchaseConflict("Inspection already recorded. Refresh orders.")
        repo.change_delivery(order_id, change, staff_id, target)
        return target
