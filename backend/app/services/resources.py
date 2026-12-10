"""Categories, resources, manager assignments, weekly schedules and blocked slots."""

import uuid
from datetime import datetime, time
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, NotFound
from app.core.permissions import RoleId
from app.models import (
    AvailabilitySchedule,
    BlockedSlot,
    Booking,
    Resource,
    ResourceCategory,
    ResourceManager,
    User,
)
from app.services import audit
from app.services.notifications import notify
from app.services.scope import (
    get_resource_in_tenant,
    is_admin,
    managed_resource_ids,
    require_can_manage,
)
from app.utils.search import ESCAPE, contains_pattern
from app.utils.time import to_utc, utcnow

# ---------------------------------------------------------------- categories


def list_categories(db: Session, tenant_id: uuid.UUID) -> list[ResourceCategory]:
    return list(
        db.scalars(
            select(ResourceCategory)
            .where(ResourceCategory.tenant_id == tenant_id)
            .order_by(ResourceCategory.name)
        )
    )


def _get_category(db: Session, tenant_id: uuid.UUID, category_id: uuid.UUID) -> ResourceCategory:
    category = db.get(ResourceCategory, category_id)
    if category is None or category.tenant_id != tenant_id:
        raise NotFound("Category not found")
    return category


def create_category(
    db: Session, *, admin: User, name: str, description: str | None, ip: str
) -> ResourceCategory:
    category = ResourceCategory(tenant_id=admin.tenant_id, name=name, description=description)
    db.add(category)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("A category with this name already exists")
    audit.record(
        db,
        tenant_id=admin.tenant_id,
        actor_id=admin.id,
        action="category.created",
        entity_type="category",
        entity_id=category.id,
        details={"name": name},
        ip=ip,
    )
    db.commit()
    return category


def update_category(
    db: Session, *, admin: User, category_id: uuid.UUID, changes: dict[str, Any], ip: str
) -> ResourceCategory:
    category = _get_category(db, admin.tenant_id, category_id)
    for key, value in changes.items():
        setattr(category, key, value)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("A category with this name already exists")
    audit.record(
        db,
        tenant_id=admin.tenant_id,
        actor_id=admin.id,
        action="category.updated",
        entity_type="category",
        entity_id=category.id,
        details=changes,
        ip=ip,
    )
    db.commit()
    return category


def delete_category(db: Session, *, admin: User, category_id: uuid.UUID, ip: str) -> None:
    category = _get_category(db, admin.tenant_id, category_id)
    in_use = db.scalar(
        select(func.count()).select_from(Resource).where(Resource.category_id == category.id)
    )
    if in_use:
        raise Conflict(f"This category is used by {in_use} resource(s). Move them first.")
    db.delete(category)
    audit.record(
        db,
        tenant_id=admin.tenant_id,
        actor_id=admin.id,
        action="category.deleted",
        entity_type="category",
        entity_id=category_id,
        details={"name": category.name},
        ip=ip,
    )
    db.commit()


# ---------------------------------------------------------------- resources


def managers_of(db: Session, resource_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[User]]:
    result: dict[uuid.UUID, list[User]] = {rid: [] for rid in resource_ids}
    if not resource_ids:
        return result
    rows = db.execute(
        select(ResourceManager.resource_id, User)
        .join(User, User.id == ResourceManager.user_id)
        .where(ResourceManager.resource_id.in_(resource_ids))
        .order_by(User.full_name)
    )
    for resource_id, user in rows:
        result[resource_id].append(user)
    return result


def list_resources(
    db: Session,
    user: User,
    *,
    category_id: uuid.UUID | None,
    search: str | None,
    min_capacity: int | None,
    status: str | None,
    managed_only: bool,
    limit: int,
    offset: int,
) -> tuple[list[Resource], int]:
    query = select(Resource).where(Resource.tenant_id == user.tenant_id)
    managed = managed_resource_ids(db, user) if user.role_id == RoleId.MANAGER else set()
    if managed_only and not is_admin(user):
        query = query.where(Resource.id.in_(managed or {uuid.UUID(int=0)}))
    if not is_admin(user):
        # Inactive resources are hidden, except from the managers who look after them.
        query = query.where(
            or_(Resource.status != "inactive", Resource.id.in_(managed or {uuid.UUID(int=0)}))
        )
    if category_id:
        query = query.where(Resource.category_id == category_id)
    if status:
        query = query.where(Resource.status == status)
    if min_capacity:
        query = query.where(Resource.capacity >= min_capacity)
    if search:
        pattern = contains_pattern(search)
        query = query.where(
            or_(
                func.lower(Resource.name).like(pattern, escape=ESCAPE),
                func.lower(func.coalesce(Resource.building, "")).like(pattern, escape=ESCAPE),
                func.lower(func.coalesce(Resource.location, "")).like(pattern, escape=ESCAPE),
            )
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Resource.name).limit(limit).offset(offset)).unique()
    return list(rows), total


def create_resource(db: Session, *, admin: User, data: dict[str, Any], ip: str) -> Resource:
    _get_category(db, admin.tenant_id, data["category_id"])
    resource = Resource(tenant_id=admin.tenant_id, **data)
    db.add(resource)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("A resource with this name already exists")
    audit.record(
        db,
        tenant_id=admin.tenant_id,
        actor_id=admin.id,
        action="resource.created",
        entity_type="resource",
        entity_id=resource.id,
        details={"name": resource.name},
        ip=ip,
    )
    db.commit()
    db.refresh(resource)
    return resource


def _jsonable(value: Any) -> Any:
    if isinstance(value, (time, datetime, uuid.UUID)):
        return str(value)
    return value


def update_resource(
    db: Session, *, admin: User, resource_id: uuid.UUID, changes: dict[str, Any], ip: str
) -> Resource:
    resource = get_resource_in_tenant(db, admin.tenant_id, resource_id)
    if "category_id" in changes:
        _get_category(db, admin.tenant_id, changes["category_id"])
    for key, value in changes.items():
        setattr(resource, key, value)
    if resource.closing_time <= resource.opening_time:
        raise BadRequest("closing_time must be after opening_time")
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("A resource with this name already exists")
    audit.record(
        db,
        tenant_id=admin.tenant_id,
        actor_id=admin.id,
        action="resource.updated",
        entity_type="resource",
        entity_id=resource.id,
        details={key: _jsonable(value) for key, value in changes.items()},
        ip=ip,
    )
    db.commit()
    db.refresh(resource)
    return resource


def set_managers(
    db: Session, *, admin: User, resource_id: uuid.UUID, user_ids: list[uuid.UUID], ip: str
) -> list[User]:
    resource = get_resource_in_tenant(db, admin.tenant_id, resource_id)
    wanted = set(user_ids)
    users = list(
        db.scalars(
            select(User).where(
                User.id.in_(wanted or {uuid.UUID(int=0)}), User.tenant_id == admin.tenant_id
            )
        )
    )
    if len(users) != len(wanted):
        raise NotFound("One or more users were not found")
    not_managers = [u.email for u in users if u.role_id != RoleId.MANAGER or not u.is_active]
    if not_managers:
        raise BadRequest(
            "Only active users with the manager role can be assigned", details=not_managers
        )
    db.execute(delete(ResourceManager).where(ResourceManager.resource_id == resource.id))
    for user in users:
        db.add(
            ResourceManager(
                resource_id=resource.id,
                user_id=user.id,
                tenant_id=admin.tenant_id,
                assigned_by=admin.id,
            )
        )
    audit.record(
        db,
        tenant_id=admin.tenant_id,
        actor_id=admin.id,
        action="resource.managers_set",
        entity_type="resource",
        entity_id=resource.id,
        details={"user_ids": [str(u) for u in sorted(wanted)]},
        ip=ip,
    )
    db.commit()
    return sorted(users, key=lambda u: u.full_name)


# ---------------------------------------------------------------- weekly schedule


def get_schedule(db: Session, resource: Resource) -> list[dict[str, Any]]:
    custom = {
        row.weekday: row
        for row in db.scalars(
            select(AvailabilitySchedule).where(AvailabilitySchedule.resource_id == resource.id)
        )
    }
    days = []
    for weekday in range(7):
        row = custom.get(weekday)
        if row is None:
            days.append(
                {
                    "weekday": weekday,
                    "is_closed": False,
                    "open_time": resource.opening_time,
                    "close_time": resource.closing_time,
                    "custom": False,
                }
            )
        else:
            days.append(
                {
                    "weekday": weekday,
                    "is_closed": row.is_closed,
                    "open_time": row.open_time,
                    "close_time": row.close_time,
                    "custom": True,
                }
            )
    return days


def put_schedule(
    db: Session, *, user: User, resource_id: uuid.UUID, days: list[dict[str, Any]], ip: str
) -> list[dict[str, Any]]:
    """Replace the custom weekly hours. Weekdays not listed fall back to the default hours."""
    resource = get_resource_in_tenant(db, user.tenant_id, resource_id)
    require_can_manage(db, user, resource.id)
    db.execute(delete(AvailabilitySchedule).where(AvailabilitySchedule.resource_id == resource.id))
    for day in days:
        db.add(
            AvailabilitySchedule(
                resource_id=resource.id,
                tenant_id=resource.tenant_id,
                weekday=day["weekday"],
                is_closed=day["is_closed"],
                open_time=None if day["is_closed"] else day["open_time"],
                close_time=None if day["is_closed"] else day["close_time"],
            )
        )
    audit.record(
        db,
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action="resource.schedule_set",
        entity_type="resource",
        entity_id=resource.id,
        details={"days": [{k: _jsonable(v) for k, v in d.items()} for d in days]},
        ip=ip,
    )
    db.commit()
    return get_schedule(db, resource)


# ---------------------------------------------------------------- blocked slots


def list_blocks(
    db: Session,
    resource: Resource,
    *,
    start: datetime | None,
    end: datetime | None,
) -> list[BlockedSlot]:
    query = select(BlockedSlot).where(BlockedSlot.resource_id == resource.id)
    if start:
        query = query.where(BlockedSlot.end_at > to_utc(start))
    if end:
        query = query.where(BlockedSlot.start_at < to_utc(end))
    return list(db.scalars(query.order_by(BlockedSlot.start_at)))


def create_block(
    db: Session,
    *,
    user: User,
    resource_id: uuid.UUID,
    start_at: datetime,
    end_at: datetime,
    kind: str,
    reason: str | None,
    cancel_conflicting: bool,
    ip: str,
) -> BlockedSlot:
    # Lock the resource row: bookings take the same lock, so a booking cannot slip
    # in between our conflict check and the insert of the block.
    resource = get_resource_in_tenant(db, user.tenant_id, resource_id, for_update=True)
    require_can_manage(db, user, resource.id)
    start, end = to_utc(start_at), to_utc(end_at)
    if end <= utcnow():
        raise BadRequest("A block must end in the future")

    conflicts = list(
        db.scalars(
            select(Booking)
            .where(
                Booking.resource_id == resource.id,
                Booking.status.in_(("pending", "confirmed")),
                Booking.start_at < end,
                Booking.end_at > start,
            )
            .order_by(Booking.start_at)
        )
    )
    if conflicts and not cancel_conflicting:
        raise Conflict(
            f"{len(conflicts)} booking(s) overlap this period. "
            "Send cancel_conflicting=true to cancel them.",
            details=[
                {
                    "booking_id": str(b.id),
                    "start_at": b.start_at.isoformat(),
                    "end_at": b.end_at.isoformat(),
                    "status": b.status,
                }
                for b in conflicts
            ],
        )

    now = utcnow()
    for booking in conflicts:
        booking.status = "cancelled"
        booking.cancelled_at = now
        booking.cancelled_by = user.id
        booking.cancellation_reason = f"Resource unavailable ({kind})" + (
            f": {reason}" if reason else ""
        )
        booking.checkin_token = None
        notify(
            db,
            tenant_id=resource.tenant_id,
            user_id=booking.user_id,
            type="booking_cancelled",
            title=f"Booking cancelled: {resource.name}",
            body=(
                f"Your booking of {resource.name} starting {booking.start_at:%Y-%m-%d %H:%M} UTC "
                f"was cancelled because the resource is unavailable"
                + (f" ({reason})." if reason else ".")
            ),
            booking_id=booking.id,
        )

    block = BlockedSlot(
        tenant_id=resource.tenant_id,
        resource_id=resource.id,
        start_at=start,
        end_at=end,
        kind=kind,
        reason=reason,
        created_by=user.id,
    )
    db.add(block)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("An identical block already exists")
    audit.record(
        db,
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action="resource.blocked",
        entity_type="resource",
        entity_id=resource.id,
        details={
            "block_id": str(block.id),
            "start_at": start.isoformat(),
            "end_at": end.isoformat(),
            "kind": kind,
            "cancelled_bookings": [str(b.id) for b in conflicts],
        },
        ip=ip,
    )
    db.commit()
    return block


def delete_block(
    db: Session, *, user: User, resource_id: uuid.UUID, block_id: uuid.UUID, ip: str
) -> BlockedSlot:
    resource = get_resource_in_tenant(db, user.tenant_id, resource_id, for_update=True)
    require_can_manage(db, user, resource.id)
    block = db.get(BlockedSlot, block_id)
    if block is None or block.resource_id != resource.id:
        raise NotFound("Block not found")
    db.delete(block)
    audit.record(
        db,
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action="resource.unblocked",
        entity_type="resource",
        entity_id=resource.id,
        details={"block_id": str(block_id)},
        ip=ip,
    )
    db.commit()
    # The freed period may let someone on the waitlist in.
    from app.services import waitlist

    waitlist.process_resource(db, resource.tenant_id, resource.id)
    return block


def resource_view(db: Session, user: User, resources: list[Resource]) -> list[dict[str, Any]]:
    """Resource data plus managers and whether this user may manage each one."""
    managers = managers_of(db, [r.id for r in resources])
    managed = managed_resource_ids(db, user)
    admin = is_admin(user)
    return [
        {
            "resource": r,
            "managers": managers.get(r.id, []),
            "can_manage": admin or r.id in managed,
        }
        for r in resources
    ]
