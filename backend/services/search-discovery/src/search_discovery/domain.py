from uuid import UUID

from pydantic import BaseModel, Field, StrictBool


class Ingredient(BaseModel):
    name: str = Field(max_length=100)
    strength: str = Field(max_length=100)


class ProductRecord(BaseModel):
    tenant_id: UUID
    id: UUID
    published: StrictBool
    name: str = Field(min_length=1, max_length=255)
    sku: str = Field(min_length=1, max_length=100)
    category: str = Field(min_length=1, max_length=160)
    manufacturer: str | None = Field(None, max_length=160)
    dosage_form: str | None = Field(None, max_length=100)
    pack_size: str | None = Field(None, max_length=100)
    composition: str | None = Field(None, max_length=500)
    strength: str | None = Field(None, max_length=100)
    ingredients: list[Ingredient] | None = Field(None, max_length=32)

    def row(self):
        ingredients = " ".join(f"{i.name} {i.strength}" for i in self.ingredients or [])
        if not ingredients:
            ingredients = " ".join(filter(None, [self.composition, self.strength]))
        return (self.tenant_id, self.id, self.name, self.sku, self.manufacturer or "",
                self.category, self.dosage_form or "", self.pack_size or "", ingredients)


class Change(BaseModel):
    revision: int = Field(strict=True, gt=0)
    product_id: UUID
    product: ProductRecord | None


class ChangePage(BaseModel):
    tenant_id: UUID
    changes: list[Change] = Field(max_length=250)
    next_revision: int = Field(strict=True, ge=0)
    has_more: StrictBool

    def validate_for(self, tenant_id: UUID, after: int) -> None:
        if self.tenant_id != tenant_id or (self.has_more and not self.changes):
            raise ValueError("Invalid change page")
        for change in self.changes:
            product = change.product
            if change.revision <= after or (product is not None and (
                product.tenant_id != tenant_id or not product.published
                or product.id != change.product_id
            )):
                raise ValueError("Unexpected product or revision")
            after = change.revision
        if self.next_revision != after:
            raise ValueError("Invalid checkpoint")
