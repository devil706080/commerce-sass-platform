import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from pydantic import ValidationError

from catalogue.api.schemas.product import ProductCreate, ProductUpdate
from catalogue.config.settings import Settings
from catalogue.repositories.category_repository import CategoryRepository
from catalogue.repositories.product_repository import ProductRepository


def medicine(**changes):
    values = dict(sku="A", name="Sample", price_cents=100, manufacturer="Maker",
                  category_id=uuid4(), product_type="medicine", dosage_form="Cream",
                  pack_size="30 g", ingredients=[{"name": "Ingredient", "strength": "1% w/w"}])
    return ProductCreate.model_validate({**values, **changes})


@pytest.mark.parametrize("changes", [
    {"manufacturer": " "}, {"category_id": None}, {"category_ids": [uuid4()]},
    {"pack_size": ""}, {"ingredients": []}, {"dosage_form": " "},
    {"ingredients": [{"name": "A", "strength": "mg"}]},
    {"ingredients": [{"name": "", "strength": "10 mg"}]},
    {"published": True, "prescription_required": True},
    {"delivery_days": 0}, {"recommendation_url": "javascript:alert(1)"},
])
def test_incomplete_or_invalid_details_are_rejected(changes):
    with pytest.raises(ValidationError):
        medicine(**changes)


def test_partial_edit_preserves_missing_fields():
    assert ProductUpdate(name="New").model_dump(exclude_unset=True) == {"name": "New"}
    for changes in ({"category_id": None}, {"manufacturer": " "}, {"pack_size": None},
                    {"prescription_required": "false"}):
        with pytest.raises(ValidationError):
            ProductUpdate(**changes)


def test_general_product_and_combination():
    assert medicine(product_type="general", dosage_form=None, ingredients=[]).ingredients == []
    ingredients = [{"name": "A", "strength": "125 mg/5 mL"}, {"name": "B", "strength": "2 mg/mL"}]
    assert medicine(ingredients=ingredients).model_dump()["ingredients"] == ingredients


def test_category_and_pharmacy_transaction():
    url = os.environ.get("CATALOGUE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Disposable PostgreSQL database required")
    schema = "test_" + uuid4().hex
    settings = Settings(database_url=url, schema_name=schema)
    repo = ProductRepository(settings)
    first, second = uuid4(), uuid4()
    with psycopg.connect(url, autocommit=True) as db:
        db.execute(f"CREATE SCHEMA {schema}")
        try:
            migrations = Path(__file__).parents[1] / "migrations"
            for path in sorted(migrations.glob("*.sql")):
                with db.transaction():
                    db.execute(path.read_text().replace("{schema}", schema).replace("{runtime}", "CURRENT_USER"))
                if path.name.startswith("001"):
                    db.execute(f"CREATE TABLE {schema}.categories(id uuid PRIMARY KEY,name text,slug text,description text)")
                    db.execute(f"CREATE TABLE {schema}.product_categories(product_id uuid REFERENCES {schema}.products ON DELETE CASCADE, category_id uuid REFERENCES {schema}.categories ON DELETE CASCADE, PRIMARY KEY(product_id,category_id))")
            db.execute(f"INSERT INTO {schema}.categories(id) VALUES (%s),(%s)", (first, second))
            with pytest.raises(LookupError):
                repo.create(medicine())
            product = repo.create(medicine(category_id=first))
            assert repo.get(product.id).ingredients[0].strength == "1% w/w"
            with pytest.raises(ValueError):
                repo.update(product.id, ProductUpdate(ingredients=[]))
            with pytest.raises(LookupError):
                repo.update(product.id, ProductUpdate(name="Rejected", category_id=uuid4()))
            assert repo.get(product.id).name == "Sample"
            repo.update(product.id, ProductUpdate(category_id=second, delivery_days=2,
                                                  recommendation_url="https://example.org/source"))
            saved = repo.get(product.id)
            assert saved.delivery_days == 2 and saved.recommendation_url == "https://example.org/source"
            repo.update(product.id, ProductUpdate(delivery_days=None, recommendation_url=None))
            assert repo.get(product.id).recommendation_url is None
            assert [row[0] for row in repo.categories(product.id)] == [second]
            repo.attach_category(product.id, first)
            assert [row[0] for row in repo.categories(product.id)] == [first]
            with pytest.raises(ValueError):
                CategoryRepository(settings).delete(first)
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                db.execute(f"DELETE FROM {schema}.product_categories WHERE product_id=%s", (product.id,))
            repo.delete(product.id)
            CategoryRepository(settings).delete(first)
        finally:
            db.execute(f"DROP SCHEMA {schema} CASCADE")
