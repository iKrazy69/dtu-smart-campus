from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import ClientIP, DbSession, require_permission
from app.core.permissions import Perm
from app.models import User
from app.schemas.policy import PolicyOut, PolicyUpdate
from app.services import policies as service

router = APIRouter(prefix="/policies", tags=["policies"])

Reader = Annotated[User, Depends(require_permission(Perm.RESOURCES_READ))]
Admin = Annotated[User, Depends(require_permission(Perm.POLICIES_MANAGE))]


@router.get("")
def get_policy(user: Reader, db: DbSession) -> PolicyOut:
    """The tenant's booking rules. Readable by everyone so the app can show them."""
    return PolicyOut.model_validate(service.get_policy(db, user.tenant_id))


@router.put("")
def update_policy(body: PolicyUpdate, admin: Admin, db: DbSession, ip: ClientIP) -> PolicyOut:
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    return PolicyOut.model_validate(service.update_policy(db, admin=admin, changes=changes, ip=ip))
