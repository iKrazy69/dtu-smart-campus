"""Collects every route module under the /api/v1 prefix."""

from fastapi import APIRouter

from app.api.routes import auth, bookings, health, policies, resources, tenants, users

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(tenants.router)
api_router.include_router(users.router)
api_router.include_router(resources.categories)
api_router.include_router(resources.router)
api_router.include_router(policies.router)
api_router.include_router(bookings.availability_router)
api_router.include_router(bookings.router)
