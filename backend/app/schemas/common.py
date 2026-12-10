"""Shared schema pieces."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints


class InputModel(BaseModel):
    """Base for request bodies: unknown fields are rejected, text is trimmed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class OutputModel(BaseModel):
    """Base for responses: can be built straight from SQLAlchemy objects."""

    model_config = ConfigDict(from_attributes=True)


Password = Annotated[str, StringConstraints(min_length=10, max_length=128)]
FullName = Annotated[str, StringConstraints(min_length=1, max_length=200)]
TenantSlug = Annotated[
    str,
    StringConstraints(min_length=1, max_length=50, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$"),
]


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
