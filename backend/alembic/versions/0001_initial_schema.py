"""Initial schema: every table, constraint and index, plus roles and permissions.

Revision ID: 0001
Revises:
Create Date: 2026-12-11

Key points:
- btree_gist lets one GiST index combine "resource_id =" with "time range overlaps".
- ex_bookings_no_overlap is the database-level guarantee against double booking.
- ex_waitlist_entries_one_offer stops two waitlist users being offered the same slot.
- Composite foreign keys such as (tenant_id, resource_id) stop a row in one
  university from pointing at a row that belongs to another university.
- Role and permission rows are written here (not imported from app code) so this
  migration always produces the same result, even if the app code changes later.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ROLES = [(1, "student"), (2, "manager"), (3, "admin")]

PERMISSIONS = [
    (1, "resources:read", "View resources and their availability"),
    (2, "resources:write", "Create, edit and retire resources and categories"),
    (3, "resources:schedule", "Manage schedules and blocked slots of managed resources"),
    (4, "bookings:create", "Create, view and cancel own bookings"),
    (5, "bookings:review", "Approve, reject and cancel bookings of managed resources"),
    (6, "checkin:verify", "Verify QR or manual check-ins"),
    (7, "waitlist:join", "Join and manage own waitlist entries"),
    (8, "analytics:view", "View utilisation analytics"),
    (9, "users:manage", "Create, edit and deactivate users"),
    (10, "policies:manage", "Change the tenant booking policy"),
    (11, "audit:read", "Read the audit log"),
    (12, "reports:export", "Export booking reports"),
]

STUDENT_PERMISSIONS = [1, 4, 7]
MANAGER_PERMISSIONS = [*STUDENT_PERMISSIONS, 3, 5, 6, 8]
ADMIN_PERMISSIONS = list(range(1, 13))


def _seed_roles_and_permissions() -> None:
    roles = sa.table("roles", sa.column("id", sa.SmallInteger), sa.column("name", sa.String))
    permissions = sa.table(
        "permissions",
        sa.column("id", sa.SmallInteger),
        sa.column("code", sa.String),
        sa.column("description", sa.String),
    )
    role_permissions = sa.table(
        "role_permissions",
        sa.column("role_id", sa.SmallInteger),
        sa.column("permission_id", sa.SmallInteger),
    )
    op.bulk_insert(roles, [{"id": i, "name": n} for i, n in ROLES])
    op.bulk_insert(permissions, [{"id": i, "code": c, "description": d} for i, c, d in PERMISSIONS])
    links = []
    for role_id, perm_ids in (
        (1, STUDENT_PERMISSIONS),
        (2, MANAGER_PERMISSIONS),
        (3, ADMIN_PERMISSIONS),
    ):
        links += [{"role_id": role_id, "permission_id": p} for p in perm_ids]
    op.bulk_insert(role_permissions, links)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table(
        "permissions",
        sa.Column("id", sa.SmallInteger(), autoincrement=False, nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("description", sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_permissions")),
        sa.UniqueConstraint("code", name=op.f("uq_permissions_code")),
    )
    op.create_table(
        "roles",
        sa.Column("id", sa.SmallInteger(), autoincrement=False, nullable=False),
        sa.Column("name", sa.String(length=30), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
        sa.UniqueConstraint("name", name=op.f("uq_roles_name")),
    )
    op.create_table(
        "tenants",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("slug", sa.String(length=50), nullable=False),
        sa.Column("timezone", sa.String(length=64), server_default="Asia/Kolkata", nullable=False),
        sa.Column("allowed_email_domain", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name=op.f("ck_tenants_slug_format")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tenants")),
        sa.UniqueConstraint("slug", name=op.f("uq_tenants_slug")),
    )
    op.create_table(
        "resource_categories",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_resource_categories_tenant_id_tenants")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resource_categories")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_resource_categories_tenant_id_id")),
        sa.UniqueConstraint(
            "tenant_id", "name", name=op.f("uq_resource_categories_tenant_id_name")
        ),
    )
    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.SmallInteger(), nullable=False),
        sa.Column("permission_id", sa.SmallInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["permissions.id"],
            name=op.f("fk_role_permissions_permission_id_permissions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_role_permissions_role_id_roles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("role_id", "permission_id", name=op.f("pk_role_permissions")),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.SmallInteger(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], name=op.f("fk_users_role_id_roles")),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_users_tenant_id_tenants")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("tenant_id", "email", name=op.f("uq_users_tenant_id_email")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_users_tenant_id_id")),
    )
    op.create_index("ix_users_tenant_role", "users", ["tenant_id", "role_id"], unique=False)
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_audit_logs_actor_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_audit_logs_tenant_id_tenants")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index(
        "ix_audit_logs_entity", "audit_logs", ["entity_type", "entity_id"], unique=False
    )
    op.create_index(
        "ix_audit_logs_tenant_created", "audit_logs", ["tenant_id", "created_at"], unique=False
    )
    op.create_table(
        "booking_policies",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("max_duration_minutes", sa.Integer(), server_default="240", nullable=False),
        sa.Column("min_duration_minutes", sa.Integer(), server_default="30", nullable=False),
        sa.Column("advance_booking_days", sa.Integer(), server_default="30", nullable=False),
        sa.Column("cancellation_deadline_hours", sa.Integer(), server_default="2", nullable=False),
        sa.Column("buffer_minutes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("slot_minutes", sa.Integer(), server_default="30", nullable=False),
        sa.Column("max_active_bookings_per_user", sa.Integer(), server_default="5", nullable=False),
        sa.Column("waitlist_offer_minutes", sa.Integer(), server_default="30", nullable=False),
        sa.Column("checkin_grace_minutes", sa.Integer(), server_default="15", nullable=False),
        sa.Column(
            "checkin_opens_minutes_before", sa.Integer(), server_default="15", nullable=False
        ),
        sa.Column("reminder_minutes_before", sa.Integer(), server_default="60", nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "advance_booking_days > 0", name=op.f("ck_booking_policies_advance_days_positive")
        ),
        sa.CheckConstraint(
            "buffer_minutes >= 0", name=op.f("ck_booking_policies_buffer_non_negative")
        ),
        sa.CheckConstraint(
            "cancellation_deadline_hours >= 0",
            name=op.f("ck_booking_policies_cancel_deadline_non_negative"),
        ),
        sa.CheckConstraint(
            "checkin_grace_minutes >= 0", name=op.f("ck_booking_policies_grace_non_negative")
        ),
        sa.CheckConstraint(
            "checkin_opens_minutes_before >= 0",
            name=op.f("ck_booking_policies_checkin_opens_non_negative"),
        ),
        sa.CheckConstraint(
            "max_active_bookings_per_user > 0", name=op.f("ck_booking_policies_max_active_positive")
        ),
        sa.CheckConstraint(
            "max_duration_minutes >= min_duration_minutes",
            name=op.f("ck_booking_policies_max_ge_min"),
        ),
        sa.CheckConstraint(
            "min_duration_minutes > 0", name=op.f("ck_booking_policies_min_duration_positive")
        ),
        sa.CheckConstraint(
            "reminder_minutes_before >= 0", name=op.f("ck_booking_policies_reminder_non_negative")
        ),
        sa.CheckConstraint(
            "slot_minutes IN (5, 10, 15, 20, 30, 60)",
            name=op.f("ck_booking_policies_slot_minutes_allowed"),
        ),
        sa.CheckConstraint(
            "waitlist_offer_minutes > 0", name=op.f("ck_booking_policies_offer_minutes_positive")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_booking_policies_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_booking_policies_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("tenant_id", name=op.f("pk_booking_policies")),
    )
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["replaced_by_id"],
            ["refresh_tokens.id"],
            name=op.f("fk_refresh_tokens_replaced_by_id_refresh_tokens"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_refresh_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
    )
    op.create_index("ix_refresh_tokens_family_id", "refresh_tokens", ["family_id"], unique=False)
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"], unique=False)
    op.create_table(
        "resources",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("building", sa.String(length=150), nullable=True),
        sa.Column("location", sa.String(length=255), nullable=True),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column(
            "facilities",
            postgresql.ARRAY(sa.String(length=100)),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column(
            "requires_approval", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("max_duration_minutes", sa.Integer(), nullable=True),
        sa.Column("buffer_minutes", sa.Integer(), nullable=True),
        sa.Column("advance_booking_days", sa.Integer(), nullable=True),
        sa.Column("cancellation_deadline_hours", sa.Integer(), nullable=True),
        sa.Column("opening_time", sa.Time(), server_default=sa.text("'08:00'"), nullable=False),
        sa.Column("closing_time", sa.Time(), server_default=sa.text("'20:00'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active', 'maintenance', 'inactive')",
            name=op.f("ck_resources_status_valid"),
        ),
        sa.CheckConstraint(
            "advance_booking_days IS NULL OR advance_booking_days > 0",
            name=op.f("ck_resources_advance_days_positive"),
        ),
        sa.CheckConstraint(
            "buffer_minutes IS NULL OR buffer_minutes >= 0",
            name=op.f("ck_resources_buffer_non_negative"),
        ),
        sa.CheckConstraint(
            "cancellation_deadline_hours IS NULL OR cancellation_deadline_hours >= 0",
            name=op.f("ck_resources_cancel_deadline_non_negative"),
        ),
        sa.CheckConstraint("capacity > 0", name=op.f("ck_resources_capacity_positive")),
        sa.CheckConstraint(
            "closing_time > opening_time", name=op.f("ck_resources_closing_after_opening")
        ),
        sa.CheckConstraint(
            "max_duration_minutes IS NULL OR max_duration_minutes > 0",
            name=op.f("ck_resources_max_duration_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "category_id"],
            ["resource_categories.tenant_id", "resource_categories.id"],
            name=op.f("fk_resources_tenant_id_category_id_resource_categories"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_resources_tenant_id_tenants")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resources")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_resources_tenant_id_id")),
        sa.UniqueConstraint("tenant_id", "name", name=op.f("uq_resources_tenant_id_name")),
    )
    op.create_index(
        "ix_resources_tenant_category", "resources", ["tenant_id", "category_id"], unique=False
    )
    op.create_table(
        "availability_schedules",
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("weekday", sa.SmallInteger(), autoincrement=False, nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("open_time", sa.Time(), nullable=True),
        sa.Column("close_time", sa.Time(), nullable=True),
        sa.Column("is_closed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.CheckConstraint(
            "is_closed OR (open_time IS NOT NULL AND close_time IS NOT NULL AND close_time > open_time)",
            name=op.f("ck_availability_schedules_hours_valid"),
        ),
        sa.CheckConstraint(
            "weekday BETWEEN 0 AND 6", name=op.f("ck_availability_schedules_weekday_range")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["resources.tenant_id", "resources.id"],
            name=op.f("fk_availability_schedules_tenant_id_resource_id_resources"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_availability_schedules_tenant_id_tenants")
        ),
        sa.PrimaryKeyConstraint("resource_id", "weekday", name=op.f("pk_availability_schedules")),
    )
    op.create_table(
        "blocked_slots",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(length=20), server_default="blocked", nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('maintenance', 'blocked')", name=op.f("ck_blocked_slots_kind_valid")
        ),
        sa.CheckConstraint("end_at > start_at", name=op.f("ck_blocked_slots_end_after_start")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_blocked_slots_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["resources.tenant_id", "resources.id"],
            name=op.f("fk_blocked_slots_tenant_id_resource_id_resources"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_blocked_slots_tenant_id_tenants")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_blocked_slots")),
        sa.UniqueConstraint(
            "resource_id",
            "start_at",
            "end_at",
            name=op.f("uq_blocked_slots_resource_id_start_at_end_at"),
        ),
    )
    op.create_index(
        "ix_blocked_slots_resource_start",
        "blocked_slots",
        ["resource_id", "start_at"],
        unique=False,
    )
    op.create_table(
        "bookings",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("buffer_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "period",
            postgresql.TSTZRANGE(),
            sa.Computed("tstzrange(start_at, buffer_end_at, '[)')", persisted=True),
            nullable=False,
        ),
        sa.Column("purpose", sa.String(length=500), nullable=False),
        sa.Column("attendees", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.String(length=500), nullable=True),
        sa.Column("cancelled_by", sa.Uuid(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancellation_reason", sa.String(length=500), nullable=True),
        sa.Column("checkin_token", sa.String(length=64), nullable=True),
        sa.Column("reminder_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        postgresql.ExcludeConstraint(
            (sa.column("resource_id"), "="),
            (sa.column("period"), "&&"),
            where=sa.text("status IN ('pending', 'confirmed', 'completed', 'no_show')"),
            using="gist",
            name="ex_bookings_no_overlap",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'confirmed', 'rejected', 'cancelled', 'completed', 'no_show')",
            name=op.f("ck_bookings_status_valid"),
        ),
        sa.CheckConstraint(
            "attendees IS NULL OR attendees > 0", name=op.f("ck_bookings_attendees_positive")
        ),
        sa.CheckConstraint(
            "buffer_end_at >= end_at", name=op.f("ck_bookings_buffer_end_after_end")
        ),
        sa.CheckConstraint("end_at > start_at", name=op.f("ck_bookings_end_after_start")),
        sa.ForeignKeyConstraint(
            ["cancelled_by"],
            ["users.id"],
            name=op.f("fk_bookings_cancelled_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["decided_by"],
            ["users.id"],
            name=op.f("fk_bookings_decided_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["resources.tenant_id", "resources.id"],
            name=op.f("fk_bookings_tenant_id_resource_id_resources"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name=op.f("fk_bookings_tenant_id_user_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_bookings_tenant_id_tenants")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bookings")),
        sa.UniqueConstraint("checkin_token", name=op.f("uq_bookings_checkin_token")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_bookings_tenant_id_id")),
    )
    op.create_index(
        "ix_bookings_resource_start", "bookings", ["resource_id", "start_at"], unique=False
    )
    op.create_index(
        "ix_bookings_tenant_status_start",
        "bookings",
        ["tenant_id", "status", "start_at"],
        unique=False,
    )
    op.create_index("ix_bookings_user_start", "bookings", ["user_id", "start_at"], unique=False)
    op.create_table(
        "resource_managers",
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("assigned_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["assigned_by"],
            ["users.id"],
            name=op.f("fk_resource_managers_assigned_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["resources.tenant_id", "resources.id"],
            name=op.f("fk_resource_managers_tenant_id_resource_id_resources"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name=op.f("fk_resource_managers_tenant_id_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_resource_managers_tenant_id_tenants")
        ),
        sa.PrimaryKeyConstraint("resource_id", "user_id", name=op.f("pk_resource_managers")),
    )
    op.create_index("ix_resource_managers_user_id", "resource_managers", ["user_id"], unique=False)
    op.create_table(
        "checkins",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column(
            "checked_in_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("verified_by", sa.Uuid(), nullable=True),
        sa.Column("method", sa.String(length=10), nullable=False),
        sa.CheckConstraint("method IN ('qr', 'manual')", name=op.f("ck_checkins_method_valid")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "booking_id"],
            ["bookings.tenant_id", "bookings.id"],
            name=op.f("fk_checkins_tenant_id_booking_id_bookings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_checkins_tenant_id_tenants")
        ),
        sa.ForeignKeyConstraint(
            ["verified_by"],
            ["users.id"],
            name=op.f("fk_checkins_verified_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checkins")),
        sa.UniqueConstraint("booking_id", name=op.f("uq_checkins_booking_id")),
    )
    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.String(length=50), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("email_status", sa.String(length=10), server_default="pending", nullable=False),
        sa.Column("email_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "email_status IN ('pending', 'sent', 'failed', 'skipped')",
            name=op.f("ck_notifications_email_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["booking_id"],
            ["bookings.id"],
            name=op.f("fk_notifications_booking_id_bookings"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name=op.f("fk_notifications_tenant_id_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_notifications_tenant_id_tenants")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
    )
    op.create_index(
        "ix_notifications_email_pending",
        "notifications",
        ["created_at"],
        unique=False,
        postgresql_where=sa.text("email_status = 'pending'"),
    )
    op.create_index(
        "ix_notifications_user_created", "notifications", ["user_id", "created_at"], unique=False
    )
    op.create_table(
        "waitlist_entries",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "period",
            postgresql.TSTZRANGE(),
            sa.Computed("tstzrange(start_at, end_at, '[)')", persisted=True),
            nullable=False,
        ),
        sa.Column("purpose", sa.String(length=500), nullable=False),
        sa.Column("attendees", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="waiting", nullable=False),
        sa.Column("offered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("offer_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("booking_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        postgresql.ExcludeConstraint(
            (sa.column("resource_id"), "="),
            (sa.column("period"), "&&"),
            where=sa.text("status = 'offered'"),
            using="gist",
            name="ex_waitlist_entries_one_offer",
        ),
        sa.CheckConstraint(
            "status <> 'offered' OR (offered_at IS NOT NULL AND offer_expires_at IS NOT NULL)",
            name=op.f("ck_waitlist_entries_offer_has_expiry"),
        ),
        sa.CheckConstraint(
            "status IN ('waiting', 'offered', 'accepted', 'declined', 'expired', 'cancelled')",
            name=op.f("ck_waitlist_entries_status_valid"),
        ),
        sa.CheckConstraint(
            "attendees IS NULL OR attendees > 0",
            name=op.f("ck_waitlist_entries_attendees_positive"),
        ),
        sa.CheckConstraint("end_at > start_at", name=op.f("ck_waitlist_entries_end_after_start")),
        sa.ForeignKeyConstraint(
            ["booking_id"],
            ["bookings.id"],
            name=op.f("fk_waitlist_entries_booking_id_bookings"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["resources.tenant_id", "resources.id"],
            name=op.f("fk_waitlist_entries_tenant_id_resource_id_resources"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name=op.f("fk_waitlist_entries_tenant_id_user_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_waitlist_entries_tenant_id_tenants")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_waitlist_entries")),
    )
    op.create_index(
        "ix_waitlist_entries_resource_status_created",
        "waitlist_entries",
        ["resource_id", "status", "created_at"],
        unique=False,
    )
    op.create_index("ix_waitlist_entries_user_id", "waitlist_entries", ["user_id"], unique=False)
    op.create_index(
        "uq_waitlist_entries_open_request",
        "waitlist_entries",
        ["user_id", "resource_id", "start_at", "end_at"],
        unique=True,
        postgresql_where=sa.text("status IN ('waiting', 'offered')"),
    )

    _seed_roles_and_permissions()


def downgrade() -> None:
    op.drop_index(
        "uq_waitlist_entries_open_request",
        table_name="waitlist_entries",
        postgresql_where=sa.text("status IN ('waiting', 'offered')"),
    )
    op.drop_index("ix_waitlist_entries_user_id", table_name="waitlist_entries")
    op.drop_index("ix_waitlist_entries_resource_status_created", table_name="waitlist_entries")
    op.drop_table("waitlist_entries")
    op.drop_index("ix_notifications_user_created", table_name="notifications")
    op.drop_index(
        "ix_notifications_email_pending",
        table_name="notifications",
        postgresql_where=sa.text("email_status = 'pending'"),
    )
    op.drop_table("notifications")
    op.drop_table("checkins")
    op.drop_index("ix_resource_managers_user_id", table_name="resource_managers")
    op.drop_table("resource_managers")
    op.drop_index("ix_bookings_user_start", table_name="bookings")
    op.drop_index("ix_bookings_tenant_status_start", table_name="bookings")
    op.drop_index("ix_bookings_resource_start", table_name="bookings")
    op.drop_table("bookings")
    op.drop_index("ix_blocked_slots_resource_start", table_name="blocked_slots")
    op.drop_table("blocked_slots")
    op.drop_table("availability_schedules")
    op.drop_index("ix_resources_tenant_category", table_name="resources")
    op.drop_table("resources")
    op.drop_index("ix_refresh_tokens_user_id", table_name="refresh_tokens")
    op.drop_index("ix_refresh_tokens_family_id", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
    op.drop_table("booking_policies")
    op.drop_index("ix_audit_logs_tenant_created", table_name="audit_logs")
    op.drop_index("ix_audit_logs_entity", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index("ix_users_tenant_role", table_name="users")
    op.drop_table("users")
    op.drop_table("role_permissions")
    op.drop_table("resource_categories")
    op.drop_table("tenants")
    op.drop_table("roles")
    op.drop_table("permissions")
    op.execute("DROP EXTENSION IF EXISTS btree_gist")
