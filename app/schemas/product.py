"""Validation schema for product create/edit."""

from decimal import Decimal

from pydantic import BaseModel, Field, field_validator


class ProductData(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    sku: str | None = Field(default=None, max_length=50)
    description: str | None = Field(default=None, max_length=500)
    category_id: int | None = None
    unit_price: Decimal = Field(gt=0, le=Decimal("999999999.99"))
    quantity_in_stock: int = Field(ge=0, le=1_000_000_000)
    low_stock_threshold: int = Field(default=5, ge=0, le=1_000_000_000)

    @field_validator("name", "sku", "description")
    @classmethod
    def strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("category_id")
    @classmethod
    def category_optional(cls, value: int | None) -> int | None:
        return None if value in (None, 0) else value
