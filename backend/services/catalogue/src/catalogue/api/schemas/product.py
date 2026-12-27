from uuid import UUID
from pydantic import BaseModel, Field

class ProductDetails(BaseModel):
    manufacturer: str | None = Field(default=None, max_length=160)
    composition: str | None = Field(default=None, max_length=500)
    strength: str | None = Field(default=None, max_length=100)
    dosage_form: str | None = Field(default=None, max_length=100)
    pack_size: str | None = Field(default=None, max_length=100)
    prescription_required: bool = Field(default=False, strict=True)


class ProductCreate(ProductDetails):
    sku: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    price_cents: int = Field(ge=0)
    published: bool = False

class Product(ProductCreate):
    id: UUID

class ProductUpdate(ProductDetails):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    price_cents: int | None = Field(default=None, ge=0)
    published: bool | None = None
