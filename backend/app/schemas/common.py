"""Pydantic base models and pagination envelopes."""
from datetime import UTC, datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, field_validator

T = TypeVar('T')


class CreateModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class PatchModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ReadModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra='ignore')

    @field_validator('*', mode='after')
    @classmethod
    def normalize_datetime(cls, value):
        if isinstance(value, datetime):
            if value.tzinfo is None:
                return value.replace(tzinfo=UTC)
            return value.astimezone(UTC)
        return value


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int
