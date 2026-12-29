from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field

CategoryIcon = Literal[
    "aid", "bag", "bear", "bottles", "brush", "care",
    "cream", "device", "feeding", "gauze", "heat", "herbal",
    "hygiene", "mask", "medicine", "oral", "skin", "soap",
    "socks", "tablets", "tissue", "towel", "vitamins",
]


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    description: str | None = None
    icon_key: CategoryIcon | None = None

class Category(CategoryCreate):
    id: UUID

class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    icon_key: CategoryIcon | None = None
