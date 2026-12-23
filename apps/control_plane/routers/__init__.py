"""Sub-router control plane /admin/v1, dirakit tanpa mengubah kontrak API."""

from fastapi import APIRouter

from apps.control_plane.routers import (
    api_keys,
    audit,
    auth_routes,
    compliance,
    incidents,
    policies,
    tenants,
    upstreams,
)

router = APIRouter()
for _sub in (auth_routes, tenants, api_keys, policies, upstreams, audit,
             compliance, incidents):
    router.include_router(_sub.router)

__all__ = ["router"]
