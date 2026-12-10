"""Roles and permission codes.

A permission says WHAT action is allowed (e.g. review bookings). The service
layer then checks WHICH objects: an admin acts on the whole tenant, a manager
only on resources assigned to them, a student only on their own bookings.

The same data is seeded into the `roles`, `permissions` and `role_permissions`
tables by the first migration. A test checks that both copies agree.
"""

from enum import IntEnum, StrEnum


class RoleId(IntEnum):
    STUDENT = 1
    MANAGER = 2
    ADMIN = 3


ROLE_NAMES: dict[RoleId, str] = {
    RoleId.STUDENT: "student",
    RoleId.MANAGER: "manager",
    RoleId.ADMIN: "admin",
}


class Perm(StrEnum):
    RESOURCES_READ = "resources:read"
    RESOURCES_WRITE = "resources:write"
    RESOURCES_SCHEDULE = "resources:schedule"
    BOOKINGS_CREATE = "bookings:create"
    BOOKINGS_REVIEW = "bookings:review"
    CHECKIN_VERIFY = "checkin:verify"
    WAITLIST_JOIN = "waitlist:join"
    ANALYTICS_VIEW = "analytics:view"
    USERS_MANAGE = "users:manage"
    POLICIES_MANAGE = "policies:manage"
    AUDIT_READ = "audit:read"
    REPORTS_EXPORT = "reports:export"


_STUDENT = {Perm.RESOURCES_READ, Perm.BOOKINGS_CREATE, Perm.WAITLIST_JOIN}
_MANAGER = _STUDENT | {
    Perm.RESOURCES_SCHEDULE,
    Perm.BOOKINGS_REVIEW,
    Perm.CHECKIN_VERIFY,
    Perm.ANALYTICS_VIEW,
}
_ADMIN = set(Perm)

ROLE_PERMISSIONS: dict[RoleId, set[Perm]] = {
    RoleId.STUDENT: _STUDENT,
    RoleId.MANAGER: _MANAGER,
    RoleId.ADMIN: _ADMIN,
}
