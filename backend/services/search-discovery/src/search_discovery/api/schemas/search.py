from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SearchQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    q: str = Field(min_length=2, max_length=100)
    category: str | None = Field(None, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=160)
    manufacturer: str | None = Field(None, min_length=1, max_length=160)
    dosage_form: str | None = Field(None, min_length=1, max_length=100)
    limit: int = Field(24, ge=1, le=50)
    cursor: str | None = Field(None, max_length=96)


class Hit(BaseModel):
    product_id: UUID
    name: str
    manufacturer: str
    dosage_form: str
    pack_size: str


class Results(BaseModel):
    items: list[Hit]
    next_cursor: str | None
