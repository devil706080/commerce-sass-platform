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
