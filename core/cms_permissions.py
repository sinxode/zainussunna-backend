"""
Server-side authentication & authorization helpers for Zainussunna Academy CMS.
Enforces HTTP-only session cookies with CSRF protection and extensible admin roles.
"""
from rest_framework import permissions
from rest_framework.authentication import SessionAuthentication


SENSITIVE_DETAIL_KEYS = {
    "password",
    "current_password",
    "new_password",
    "confirm_password",
    "token",
    "access",
    "refresh",
    "secret",
    "csrf",
    "csrftoken",
    "cookie",
    "authorization",
}


class CMSSessionAuthentication(SessionAuthentication):
    """
    DRF SessionAuthentication that enforces Django CSRF validation on unsafe requests
    and returns HTTP 401/403 consistently when unauthenticated.
    """

    def authenticate_header(self, request):
        return "Session"


def get_client_ip(request):
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def get_cms_profile(user):
    if not user or not getattr(user, "is_authenticated", False):
        return None
    return getattr(user, "cms_profile", None)


def get_cms_role(user):
    if not user or not getattr(user, "is_authenticated", False):
        return None
    if user.is_superuser:
        return "super_admin"
    profile = get_cms_profile(user)
    if profile and profile.is_active:
        return profile.role
    return None


def is_cms_admin(user):
    if not user or not getattr(user, "is_authenticated", False) or not user.is_active:
        return False
    if user.is_superuser:
        return True
    profile = get_cms_profile(user)
    return bool(profile and profile.is_active and profile.role in ("super_admin", "editor"))


def sanitize_log_details(data):
    if isinstance(data, dict):
        cleaned = {}
        for k, v in data.items():
            key_lower = str(k).lower()
            if any(s in key_lower for s in SENSITIVE_DETAIL_KEYS):
                continue
            cleaned[k] = sanitize_log_details(v)
        return cleaned
    if isinstance(data, list):
        return [sanitize_log_details(item) for item in data]
    return data


def log_cms_activity(
    request,
    action,
    resource_type,
    resource_id="",
    resource_label="",
    details=None,
    actor=None,
    actor_username="",
):
    from .cms_models import ActivityLog

    resolved_actor = actor
    if resolved_actor is None and request is not None and getattr(request.user, "is_authenticated", False):
        resolved_actor = request.user

    resolved_username = actor_username or (
        resolved_actor.username if resolved_actor else ""
    )

    ActivityLog.objects.create(
        actor=resolved_actor,
        actor_username=resolved_username[:150],
        action=action,
        resource_type=resource_type[:100],
        resource_id=str(resource_id or "")[:100],
        resource_label=str(resource_label or "")[:255],
        details=sanitize_log_details(details or {}),
        ip_address=get_client_ip(request) if request is not None else None,
        user_agent=(request.META.get("HTTP_USER_AGENT", "")[:300] if request is not None else ""),
    )


class IsCMSAdmin(permissions.BasePermission):
    """Allows access only to active authenticated CMS administrators (Super Admin or Editor)."""

    message = "Administrator authentication required."

    def has_permission(self, request, view):
        return is_cms_admin(request.user)


class IsCMSSuperAdmin(permissions.BasePermission):
    """Restricts sensitive actions (security/settings) to Super Admins."""

    message = "Super Admin privileges required."

    def has_permission(self, request, view):
        return is_cms_admin(request.user) and get_cms_role(request.user) == "super_admin"
