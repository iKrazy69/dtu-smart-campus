"""Turn models into response schemas when it takes more than `model_validate`."""

from app.models import User
from app.schemas.tenant import TenantOut
from app.schemas.user import MeOut


def me_out(user: User) -> MeOut:
    return MeOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role.name,
        is_active=user.is_active,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        tenant=TenantOut.model_validate(user.tenant),
        permissions=sorted(user.permission_codes),
    )
