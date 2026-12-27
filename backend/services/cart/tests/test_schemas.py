from uuid import uuid4

import pytest
from pydantic import ValidationError

from cart.api.schemas import CartLineCreate


def test_line_quantity_is_bounded():
    with pytest.raises(ValidationError): CartLineCreate(product_id=uuid4(), quantity=0)
    with pytest.raises(ValidationError): CartLineCreate(product_id=uuid4(), quantity=1001)


def test_line_does_not_accept_tenant_or_price_input():
    line = CartLineCreate(product_id=uuid4(), quantity=2)
    assert line.saved_for_later is False
    for extra in [{"tenant_id": uuid4()}, {"price": 10}, {"saved_for_later": "false"}]:
        with pytest.raises(ValidationError):
            CartLineCreate(product_id=uuid4(), quantity=1, **extra)
