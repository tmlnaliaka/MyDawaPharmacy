"""Shared API authorization dependencies."""
from fastapi import Depends, HTTPException

from app.api.v1.endpoints.auth import get_current_active_user
from app.models.models import User


def has_roles(user: User, *allowed_roles: str) -> bool:
    user_roles = {r.name for r in user.roles}
    return bool(user_roles & set(allowed_roles))


def has_staff_role(user: User) -> bool:
    return has_roles(user, "pharmacist", "admin")


def require_roles(*allowed_roles: str, detail: str = "Unauthorized"):
    """Return a FastAPI dependency that enforces at least one allowed role."""
    allowed_set = set(allowed_roles)

    def _dependency(current_user: User = Depends(get_current_active_user)) -> User:
        user_roles = {r.name for r in current_user.roles}
        if not (user_roles & allowed_set):
            raise HTTPException(status_code=403, detail=detail)
        return current_user

    return _dependency


require_staff = require_roles("pharmacist", "admin", detail="Unauthorized")
