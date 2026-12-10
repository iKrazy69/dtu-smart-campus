import uuid

from app.schemas.common import OutputModel


class TenantPublic(OutputModel):
    name: str
    slug: str


class TenantOut(OutputModel):
    id: uuid.UUID
    name: str
    slug: str
    timezone: str
