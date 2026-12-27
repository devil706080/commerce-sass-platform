from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, field_validator, model_validator


Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Maker = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Kind = Literal["general", "medicine"]


class Ingredient(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Label
    strength: Label

    @field_validator("strength")
    @classmethod
    def check_strength(cls, value: str) -> str:
        if not any(c in "123456789" for c in value) or not any(c.isalpha() or c == "%" for c in value):
            raise ValueError("Enter a strength with its unit, such as 125 mg/5 mL")
        return value


class ProductUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    price_cents: int | None = Field(default=None, ge=0)
    published: bool | None = Field(default=None, strict=True)
    category_id: UUID | None = None
    manufacturer: Maker | None = None
    pack_size: Label | None = None
    product_type: Kind | None = None
    dosage_form: Label | None = None
    ingredients: list[Ingredient] | None = Field(default=None, max_length=32)
    prescription_required: bool | None = Field(default=None, strict=True)
    delivery_days: int | None = Field(default=None, ge=1, le=365, strict=True)
    recommendation_url: str | None = Field(default=None, max_length=2048)

    @field_validator("recommendation_url")
    @classmethod
    def validate_link(cls, value):
        if value is None:
            return None
        link = HttpUrl(value)
        if link.scheme != "https" or link.username or link.password or len(str(link)) > 2048:
            raise ValueError("Provide a public HTTPS recommendation link")
        return str(link)

    @model_validator(mode="after")
    def reject_blank_fields(self) -> Self:
        for field in ("name", "price_cents", "published", "product_type", "manufacturer", "pack_size",
                      "category_id", "prescription_required"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} is required")
        return self


class ProductCreate(ProductUpdate):
    sku: Label
    name: str = Field(min_length=1, max_length=255)
    price_cents: int = Field(ge=0)
    published: bool = Field(default=False, strict=True)
    category_id: UUID
    product_type: Kind
    manufacturer: Maker
    pack_size: Label
    prescription_required: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def validate_product(self) -> Self:
        if self.product_type == "medicine":
            if not self.dosage_form or not self.ingredients:
                raise ValueError("Add the medicine form and at least one ingredient with strength")
        elif self.ingredients or self.dosage_form or self.prescription_required:
            raise ValueError("Select Medicine to enter medicine details")
        if self.prescription_required and self.published:
            raise ValueError("Prescription products must remain drafts until review is available")
        return self


class Product(BaseModel):
    """Existing catalogue records can be read before staff complete their details."""
    id: UUID
    sku: str
    name: str
    description: str | None = None
    price_cents: int
    published: bool
    product_type: Kind
    manufacturer: str | None = None
    pack_size: str | None = None
    composition: str | None = None
    strength: str | None = None
    dosage_form: str | None = None
    ingredients: list[Ingredient] | None = None
    prescription_required: bool = False
    delivery_days: int | None = None
    recommendation_url: str | None = None
