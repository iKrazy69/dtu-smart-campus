"""Shared schema pieces."""

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator


def _reject_nul(value: Any) -> None:
    if isinstance(value, str) and "\x00" in value:
        raise ValueError("Text may not contain NUL characters")
    if isinstance(value, (list, tuple, set)):
        for item in value:
            _reject_nul(item)


class InputModel(BaseModel):
    """Base for request bodies: unknown fields are rejected, text is trimmed,
    and NUL characters (which PostgreSQL cannot store) are refused with 422."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*", mode="before")
    @classmethod
    def no_nul_characters(cls, value: Any) -> Any:
        _reject_nul(value)
        return value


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
