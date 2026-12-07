from uuid import uuid4

import pytest
from pydantic import ValidationError

from cart.api.schemas import CartLineCreate


def test_line_quantity_is_bounded():
    with pytest.raises(ValidationError): CartLineCreate(product_id=uuid4(), quantity=0)
    with pytest.raises(ValidationError): CartLineCreate(product_id=uuid4(), quantity=1001)


def test_line_does_not_accept_tenant_or_price_input():
    line = CartLineCreate(product_id=uuid4(), quantity=2)
    assert set(line.model_dump()) == {"product_id", "variant_id", "quantity"}
