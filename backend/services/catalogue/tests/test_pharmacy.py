from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from catalogue.api.schemas.product import ProductCreate, ProductUpdate
from catalogue.repositories import product_repository as repo


def test_pharmacy_details_round_trip():
    product = ProductCreate(
        sku="A", name="Sample", price_cents=100, manufacturer="Maker",
        composition="Ingredient", strength="10 mg", dosage_form="Tablet",
        pack_size="10 tablets", prescription_required=True,
    )
    row = (uuid4(), "A", "Sample", None, 100, False, "Maker", "Ingredient",
           "10 mg", "Tablet", "10 tablets", True)
    assert repo.product_from_row(row).model_dump(exclude={"id"}) == product.model_dump()


def test_partial_edit_preserves_prescription_flag():
    assert ProductUpdate(pack_size=None).model_dump(exclude_unset=True) == {"pack_size": None}
    with pytest.raises(ValidationError):
        ProductUpdate(prescription_required="false")
    with pytest.raises(ValidationError):
        ProductUpdate(composition="x" * 501)


def test_prescription_products_cannot_be_published(monkeypatch):
    connection = MagicMock()
    monkeypatch.setattr(repo, "connect", connection)
    repository = repo.ProductRepository(MagicMock(schema_name="catalogue"))
    db = connection.return_value.__enter__.return_value
    with pytest.raises(ValueError, match="draft"):
        repository.create(ProductCreate(
            name="Sample", sku="A", price_cents=100, published=True, prescription_required=True,
        ))
    db.execute.return_value.fetchone.return_value = (True,)
    with pytest.raises(ValueError, match="draft"):
        repository.update(uuid4(), ProductUpdate(published=True))
    db.commit.assert_not_called()
