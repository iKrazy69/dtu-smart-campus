import uuid
from datetime import datetime
from typing import Literal

from pydantic import EmailStr, Field, field_validator

from app.schemas.common import FullName, InputModel, OutputModel, Password
from app.schemas.tenant import TenantOut

RoleName = Literal["student", "manager", "admin"]


class UserOut(OutputModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: RoleName
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None

    @field_validator("role", mode="before")
    @classmethod
    def role_name(cls, value: object) -> object:
        return getattr(value, "name", value)


class MeOut(UserOut):
    tenant: TenantOut
    permissions: list[str]


class UserCreate(InputModel):
    email: EmailStr
    full_name: FullName
    password: Password
    role: RoleName = "student"


class UserUpdate(InputModel):
    full_name: FullName | None = None
    role: RoleName | None = None
    is_active: bool | None = None


class MeUpdate(InputModel):
    full_name: FullName


class PasswordChange(InputModel):
    current_password: str = Field(max_length=128)
    new_password: Password
