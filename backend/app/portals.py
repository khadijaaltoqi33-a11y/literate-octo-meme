"""Role-based access foundation for the four portals. Each portal's real content arrives in Phase 5;
these endpoints exist so the frontend (and tests) can verify that RBAC is enforced server-side."""

from fastapi import APIRouter, Depends

from app.auth.deps import require_roles
from app.models import User

router = APIRouter(prefix="/api/v1/portals", tags=["portals"])

PORTAL_ROLES = {"owner": ("owner",), "financier": ("financier",), "economy": ("econ_analyst",),
                "admin": ("admin", "support")}


def _make(portal: str):
    async def access(user: User = Depends(require_roles(*PORTAL_ROLES[portal]))) -> dict:
        return {"portal": portal, "role": user.role, "allowed": True, "status": "foundation_only"}
    access.__name__ = f"{portal}_access"
    return access


for _p in PORTAL_ROLES:
    router.add_api_route(f"/{_p}/access", _make(_p), methods=["GET"])
