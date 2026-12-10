from fastapi import APIRouter

from app.api.deps import DbSession
from app.schemas.tenant import TenantPublic
from app.services.tenants import list_public_tenants

router = APIRouter(prefix="/tenants", tags=["tenants"])


@router.get("/public")
def public_tenants(db: DbSession) -> list[TenantPublic]:
    """Universities shown in the login and sign-up dropdown. No login needed."""
    return [TenantPublic.model_validate(t) for t in list_public_tenants(db)]
