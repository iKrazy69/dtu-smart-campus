"""Admin commands for setting up a real deployment.

    python -m app.cli create-tenant --name "My University" --slug my-uni
    python -m app.cli create-user --tenant my-uni --email admin@my-uni.edu --name "Admin"

The password is asked for interactively (never on the command line, where it
would end up in the shell history). Works in production, unlike app.seed.
"""

import argparse
import getpass
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select

from app.core.permissions import RoleId
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Tenant, User
from app.services.tenants import create_tenant

ROLES = {"student": RoleId.STUDENT, "manager": RoleId.MANAGER, "admin": RoleId.ADMIN}


def cmd_create_tenant(args: argparse.Namespace) -> int:
    try:
        ZoneInfo(args.timezone)
    except ZoneInfoNotFoundError:
        print(f"Unknown time zone: {args.timezone}", file=sys.stderr)
        return 1
    with SessionLocal() as db:
        if db.scalar(select(Tenant.id).where(Tenant.slug == args.slug)):
            print(f"A tenant with slug '{args.slug}' already exists", file=sys.stderr)
            return 1
        tenant = create_tenant(
            db,
            name=args.name,
            slug=args.slug,
            timezone=args.timezone,
            allowed_email_domain=args.email_domain,
        )
        db.commit()
        print(f"Created tenant {tenant.slug} ({tenant.id})")
    return 0


def read_password(prompt_twice: bool = True) -> str:
    password = getpass.getpass("Password (at least 10 characters): ")
    if len(password) < 10:
        raise SystemExit("Password too short")
    if prompt_twice and getpass.getpass("Repeat password: ") != password:
        raise SystemExit("Passwords do not match")
    return password


def cmd_create_user(args: argparse.Namespace, password: str | None = None) -> int:
    with SessionLocal() as db:
        tenant = db.scalars(select(Tenant).where(Tenant.slug == args.tenant)).first()
        if tenant is None:
            print(f"No tenant with slug '{args.tenant}'", file=sys.stderr)
            return 1
        email = args.email.strip().lower()
        if db.scalar(select(User.id).where(User.tenant_id == tenant.id, User.email == email)):
            print(f"{email} already exists in {tenant.slug}", file=sys.stderr)
            return 1
        password = password or read_password()
        db.add(
            User(
                tenant_id=tenant.id,
                role_id=ROLES[args.role],
                email=email,
                full_name=args.name,
                password_hash=hash_password(password),
            )
        )
        db.commit()
        print(f"Created {args.role} {email} in {tenant.slug}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    tenant = sub.add_parser("create-tenant", help="Add a university")
    tenant.add_argument("--name", required=True)
    tenant.add_argument("--slug", required=True, help="Short id shown at login, e.g. my-uni")
    tenant.add_argument("--timezone", default="Asia/Kolkata")
    tenant.add_argument("--email-domain", default=None, help="Limit self-registration")
    tenant.set_defaults(func=cmd_create_tenant)

    user = sub.add_parser("create-user", help="Add a user (asks for the password)")
    user.add_argument("--tenant", required=True, help="Tenant slug")
    user.add_argument("--email", required=True)
    user.add_argument("--name", required=True)
    user.add_argument("--role", choices=sorted(ROLES), default="admin")
    user.set_defaults(func=cmd_create_user)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
