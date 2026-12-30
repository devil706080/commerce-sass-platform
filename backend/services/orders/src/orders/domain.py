from enum import StrEnum


class OrderStatus(StrEnum):
    PENDING_PAYMENT = "PENDING_PAYMENT"
    CONFIRMED = "CONFIRMED"
    CANCEL_PENDING = "CANCEL_PENDING"
    CANCELLED = "CANCELLED"
    PACKED = "PACKED"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    DELIVERY_FAILED = "DELIVERY_FAILED"
    RTO_IN_TRANSIT = "RTO_IN_TRANSIT"
    RTO_RECEIVED = "RTO_RECEIVED"
    RTO_COMPLETED = "RTO_COMPLETED"


def next_fulfilment_status(status: OrderStatus) -> OrderStatus | None:
    return {
        OrderStatus.CONFIRMED: OrderStatus.PACKED,
        OrderStatus.PACKED: OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.OUT_FOR_DELIVERY: OrderStatus.DELIVERED,
    }.get(status)


def purchase_snapshot(purchase: dict) -> dict:
    lines = purchase["lines"]
    subtotal = sum(line["unit_price_minor"] * line["quantity"] for line in lines)
    tax = sum(line["tax_minor"] for line in lines)
    return {
        **purchase,
        "subtotal_minor": subtotal,
        "tax_minor": tax,
        "total_minor": subtotal + tax + purchase["delivery_minor"],
    }
