from typing import Literal

from pydantic import EmailStr, Field

from app.schemas.common import FullName, InputModel, OutputModel, Password, TenantSlug
from app.schemas.user import MeOut


class RegisterIn(InputModel):
    tenant_slug: TenantSlug
    email: EmailStr
    full_name: FullName
    password: Password


class LoginIn(InputModel):
    tenant_slug: TenantSlug
    email: EmailStr
    # No length rule beyond a maximum here: login must not reveal password rules.
    password: str = Field(min_length=1, max_length=128)


class TokenOut(OutputModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int
    user: MeOut
