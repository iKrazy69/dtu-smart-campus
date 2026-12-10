"""Import every model here so SQLAlchemy and Alembic know about all tables."""

from app.models.audit import AuditLog
from app.models.booking import Booking, CheckIn, WaitlistEntry
from app.models.notification import Notification
from app.models.resource import (
    AvailabilitySchedule,
    BlockedSlot,
    Resource,
    ResourceCategory,
    ResourceManager,
)
from app.models.tenant import BookingPolicy, Tenant
from app.models.user import Permission, RefreshToken, Role, User, role_permissions

__all__ = [
    "AuditLog",
    "AvailabilitySchedule",
    "BlockedSlot",
    "Booking",
    "BookingPolicy",
    "CheckIn",
    "Notification",
    "Permission",
    "RefreshToken",
    "Resource",
    "ResourceCategory",
    "ResourceManager",
    "Role",
    "Tenant",
    "User",
    "WaitlistEntry",
    "role_permissions",
]
