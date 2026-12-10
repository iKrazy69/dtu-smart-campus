"""Categories, resources, managers, weekly schedules and blocked slots."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime

from app.api.deps import ClientIP, DbSession, require_permission
from app.core.permissions import Perm
from app.models import User
from app.schemas.common import Page
from app.schemas.resource import (
    BlockCreate,
    BlockOut,
    CategoryIn,
    CategoryOut,
    CategoryUpdate,
    ManagerBrief,
    ManagersPut,
    ResourceCreate,
    ResourceOut,
    ResourceStatus,
    ResourceUpdate,
    ScheduleDayOut,
    SchedulePut,
)
from app.services import resources as service
from app.services.scope import get_visible_resource

Reader = Annotated[User, Depends(require_permission(Perm.RESOURCES_READ))]
Writer = Annotated[User, Depends(require_permission(Perm.RESOURCES_WRITE))]
Scheduler = Annotated[User, Depends(require_permission(Perm.RESOURCES_SCHEDULE))]

categories = APIRouter(prefix="/categories", tags=["categories"])
router = APIRouter(prefix="/resources", tags=["resources"])


def _resource_out(item: dict[str, Any]) -> ResourceOut:
    return ResourceOut.model_validate(item["resource"]).model_copy(
        update={
            "managers": [ManagerBrief.model_validate(u) for u in item["managers"]],
            "can_manage": item["can_manage"],
        }
    )


# ---------------------------------------------------------------- categories


@categories.get("")
def list_categories(user: Reader, db: DbSession) -> list[CategoryOut]:
    return [CategoryOut.model_validate(c) for c in service.list_categories(db, user.tenant_id)]


@categories.post("", status_code=status.HTTP_201_CREATED)
def create_category(body: CategoryIn, admin: Writer, db: DbSession, ip: ClientIP) -> CategoryOut:
    category = service.create_category(
        db, admin=admin, name=body.name, description=body.description, ip=ip
    )
    return CategoryOut.model_validate(category)


@categories.patch("/{category_id}")
def update_category(
    category_id: uuid.UUID, body: CategoryUpdate, admin: Writer, db: DbSession, ip: ClientIP
) -> CategoryOut:
    category = service.update_category(
        db,
        admin=admin,
        category_id=category_id,
        changes=body.model_dump(exclude_unset=True),
        ip=ip,
    )
    return CategoryOut.model_validate(category)


@categories.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: uuid.UUID, admin: Writer, db: DbSession, ip: ClientIP) -> None:
    service.delete_category(db, admin=admin, category_id=category_id, ip=ip)


# ---------------------------------------------------------------- resources


@router.get("")
def list_resources(
    user: Reader,
    db: DbSession,
    category_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    min_capacity: Annotated[int | None, Query(ge=1, le=10000)] = None,
    status: ResourceStatus | None = None,
    managed: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[ResourceOut]:
    """Browse resources. `managed=true` limits the list to resources you manage."""
    rows, total = service.list_resources(
        db,
        user,
        category_id=category_id,
        search=q,
        min_capacity=min_capacity,
        status=status,
        managed_only=managed,
        limit=limit,
        offset=offset,
    )
    items = [_resource_out(item) for item in service.resource_view(db, user, rows)]
    return Page[ResourceOut](items=items, total=total, limit=limit, offset=offset)


@router.get("/{resource_id}")
def get_resource(resource_id: uuid.UUID, user: Reader, db: DbSession) -> ResourceOut:
    resource = get_visible_resource(db, user, resource_id)
    return _resource_out(service.resource_view(db, user, [resource])[0])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_resource(
    body: ResourceCreate, admin: Writer, db: DbSession, ip: ClientIP
) -> ResourceOut:
    resource = service.create_resource(db, admin=admin, data=body.model_dump(), ip=ip)
    return _resource_out(service.resource_view(db, admin, [resource])[0])


@router.patch("/{resource_id}")
def update_resource(
    resource_id: uuid.UUID, body: ResourceUpdate, admin: Writer, db: DbSession, ip: ClientIP
) -> ResourceOut:
    resource = service.update_resource(
        db,
        admin=admin,
        resource_id=resource_id,
        changes=body.model_dump(exclude_unset=True),
        ip=ip,
    )
    return _resource_out(service.resource_view(db, admin, [resource])[0])


@router.put("/{resource_id}/managers")
def set_managers(
    resource_id: uuid.UUID, body: ManagersPut, admin: Writer, db: DbSession, ip: ClientIP
) -> list[ManagerBrief]:
    users = service.set_managers(
        db, admin=admin, resource_id=resource_id, user_ids=body.user_ids, ip=ip
    )
    return [ManagerBrief.model_validate(u) for u in users]


# ---------------------------------------------------------------- schedule


@router.get("/{resource_id}/schedule")
def get_schedule(resource_id: uuid.UUID, user: Reader, db: DbSession) -> list[ScheduleDayOut]:
    resource = get_visible_resource(db, user, resource_id)
    return [ScheduleDayOut.model_validate(d) for d in service.get_schedule(db, resource)]


@router.put("/{resource_id}/schedule")
def put_schedule(
    resource_id: uuid.UUID, body: SchedulePut, user: Scheduler, db: DbSession, ip: ClientIP
) -> list[ScheduleDayOut]:
    """Set custom hours per weekday. Weekdays you leave out use the resource's default hours."""
    days = service.put_schedule(
        db,
        user=user,
        resource_id=resource_id,
        days=[d.model_dump() for d in body.days],
        ip=ip,
    )
    return [ScheduleDayOut.model_validate(d) for d in days]


# ---------------------------------------------------------------- blocks


@router.get("/{resource_id}/blocks")
def list_blocks(
    resource_id: uuid.UUID,
    user: Reader,
    db: DbSession,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
) -> list[BlockOut]:
    resource = get_visible_resource(db, user, resource_id)
    return [
        BlockOut.model_validate(b) for b in service.list_blocks(db, resource, start=start, end=end)
    ]


@router.post("/{resource_id}/blocks", status_code=status.HTTP_201_CREATED)
def create_block(
    resource_id: uuid.UUID, body: BlockCreate, user: Scheduler, db: DbSession, ip: ClientIP
) -> BlockOut:
    """Block a period (maintenance or other). Overlapping bookings give 409 unless
    `cancel_conflicting` is true, in which case they are cancelled and their owners notified."""
    block = service.create_block(
        db,
        user=user,
        resource_id=resource_id,
        start_at=body.start_at,
        end_at=body.end_at,
        kind=body.kind,
        reason=body.reason,
        cancel_conflicting=body.cancel_conflicting,
        ip=ip,
    )
    return BlockOut.model_validate(block)


@router.delete("/{resource_id}/blocks/{block_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_block(
    resource_id: uuid.UUID, block_id: uuid.UUID, user: Scheduler, db: DbSession, ip: ClientIP
) -> None:
    service.delete_block(db, user=user, resource_id=resource_id, block_id=block_id, ip=ip)
