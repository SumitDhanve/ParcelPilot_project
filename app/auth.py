from __future__ import annotations

from .models import Principal


class AuthorizationError(PermissionError):
    pass


ROLE_PERMISSIONS = {
    "support_agent": {"documents:read", "data:read", "escalation:prepare", "escalation:confirm"},
    "operations_manager": {"documents:read", "data:read", "escalation:prepare", "escalation:confirm", "risk:read"},
    "admin": {"documents:read", "data:read", "escalation:prepare", "escalation:confirm", "risk:read"},
}


def principal_from_demo_header(role: str | None) -> Principal:
    safe_role = role if role in ROLE_PERMISSIONS else "support_agent"
    return Principal(user_id=f"demo-{safe_role}", role=safe_role, display_name=safe_role.replace("_", " ").title())


def require(principal: Principal, permission: str) -> None:
    if permission not in ROLE_PERMISSIONS.get(principal.role, set()):
        raise AuthorizationError(f"Role '{principal.role}' is not permitted to {permission}.")
