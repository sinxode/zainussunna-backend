"""
Secure CMS Authentication Views:
- CSRF bootstrap endpoint
- Rate-limited, lockout-protected Super Admin login using HTTP-only Django sessions
- Session inspection (/me)
- Session invalidation on logout
- Password change with current password verification and Django password validators
"""
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie, csrf_protect
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .cms_models import AdminUserProfile, LoginAttempt
from .cms_permissions import (
    CMSSessionAuthentication,
    IsCMSAdmin,
    get_client_ip,
    get_cms_role,
    is_cms_admin,
    log_cms_activity,
)

MAX_FAILED_LOGIN_ATTEMPTS = 5
LOGIN_ATTEMPT_WINDOW_MINUTES = 15
LOCKOUT_DURATION_MINUTES = 15


def serialize_admin_user(user):
    profile = getattr(user, "cms_profile", None)
    role = get_cms_role(user) or "super_admin"
    role_label = "Super Admin" if role == "super_admin" else "Editor"
    display_name = (
        (profile.display_name if profile and profile.display_name else "")
        or user.get_full_name()
        or user.username
    )
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "name": display_name,
        "role": role,
        "role_label": role_label,
        "is_superuser": user.is_superuser,
        "last_login": user.last_login.isoformat() if user.last_login else None,
    }


def _record_failed_attempt(username, ip_address):
    now = timezone.now()
    attempt, _ = LoginAttempt.objects.get_or_create(
        username=username,
        ip_address=ip_address,
        defaults={
            "failed_count": 0,
            "first_failed_at": now,
            "last_failed_at": now,
        },
    )
    window_start = now - timedelta(minutes=LOGIN_ATTEMPT_WINDOW_MINUTES)
    if not attempt.first_failed_at or attempt.first_failed_at < window_start:
        attempt.failed_count = 1
        attempt.first_failed_at = now
        attempt.locked_until = None
    else:
        attempt.failed_count += 1

    attempt.last_failed_at = now
    if attempt.failed_count >= MAX_FAILED_LOGIN_ATTEMPTS:
        attempt.locked_until = now + timedelta(minutes=LOCKOUT_DURATION_MINUTES)
    attempt.save()
    return attempt


class CMSCsrfView(APIView):
    """Issues a CSRF cookie for SPA clients prior to login or mutating calls."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class CMSLoginView(APIView):
    """
    Authenticates an active CMS administrator into an HTTP-only Django session.
    Enforces rate limiting & temporary lockout after repeated failed attempts.
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    @method_decorator(csrf_protect)
    def post(self, request):
        username = (request.data.get("username") or "").strip()
        password = request.data.get("password") or ""
        ip_address = get_client_ip(request)

        if not username or not password:
            return Response(
                {"error": "Username and password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        uname_key = username.lower()
        now = timezone.now()

        # Check temporary lockout on (username, ip)
        attempt = LoginAttempt.objects.filter(
            username=uname_key, ip_address=ip_address
        ).first()
        if attempt and attempt.is_locked():
            retry_after = max(1, int((attempt.locked_until - now).total_seconds()))
            return Response(
                {
                    "error": (
                        "Too many failed login attempts. "
                        f"Account temporarily locked. Try again in {max(1, retry_after // 60)} minute(s)."
                    ),
                    "retry_after": retry_after,
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        # Check IP-level burst across usernames
        ip_recent_failures = sum(
            LoginAttempt.objects.filter(
                ip_address=ip_address,
                last_failed_at__gte=now - timedelta(minutes=LOGIN_ATTEMPT_WINDOW_MINUTES),
            ).values_list("failed_count", flat=True)
        )
        if ip_recent_failures >= MAX_FAILED_LOGIN_ATTEMPTS * 3:
            return Response(
                {
                    "error": "Too many login attempts from this network. Please wait 15 minutes.",
                    "retry_after": LOCKOUT_DURATION_MINUTES * 60,
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        user = authenticate(request, username=username, password=password)
        if user is None:
            updated_attempt = _record_failed_attempt(uname_key, ip_address)
            log_cms_activity(
                request,
                action="login_failed",
                resource_type="auth",
                resource_label=username,
                details={
                    "reason": "invalid_credentials",
                    "failed_count": updated_attempt.failed_count,
                },
                actor_username=username,
            )
            if updated_attempt.is_locked():
                retry_after = max(
                    1, int((updated_attempt.locked_until - now).total_seconds())
                )
                return Response(
                    {
                        "error": (
                            "Too many failed login attempts. "
                            "Account temporarily locked for 15 minutes."
                        ),
                        "retry_after": retry_after,
                    },
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )
            return Response(
                {"error": "Invalid username or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not is_cms_admin(user):
            _record_failed_attempt(uname_key, ip_address)
            log_cms_activity(
                request,
                action="login_failed",
                resource_type="auth",
                resource_id=str(user.id),
                resource_label=user.username,
                details={"reason": "insufficient_permissions"},
                actor=user,
            )
            return Response(
                {"error": "You do not have administrator permissions for the CMS."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Clear failed attempts and rotate session cleanly
        LoginAttempt.objects.filter(username=uname_key, ip_address=ip_address).delete()
        login(request, user)
        request.session.cycle_key()

        profile, _ = AdminUserProfile.objects.get_or_create(
            user=user,
            defaults={
                "role": "super_admin" if user.is_superuser else "editor",
                "display_name": user.get_full_name() or user.username,
                "is_active": True,
            },
        )
        profile.last_login_at = now
        profile.last_login_ip = ip_address
        profile.save(update_fields=["last_login_at", "last_login_ip", "updated_at"])

        log_cms_activity(
            request,
            action="login",
            resource_type="auth",
            resource_id=str(user.id),
            resource_label=user.username,
            details={"role": get_cms_role(user)},
            actor=user,
        )

        return Response(
            {
                "authenticated": True,
                "user": serialize_admin_user(user),
                "csrfToken": get_token(request),
            },
            status=status.HTTP_200_OK,
        )


class CMSLogoutView(APIView):
    """Logs out the current CMS administrator and invalidates their server session."""

    authentication_classes = [CMSSessionAuthentication]
    permission_classes = [IsCMSAdmin]

    def post(self, request):
        user = request.user
        log_cms_activity(
            request,
            action="logout",
            resource_type="auth",
            resource_id=str(user.id),
            resource_label=user.username,
            actor=user,
        )
        logout(request)
        response = Response(
            {
                "authenticated": False,
                "message": "Signed out successfully.",
                "csrfToken": get_token(request),
            }
        )
        response.delete_cookie(settings.SESSION_COOKIE_NAME)
        return response


class CMSSessionView(APIView):
    """Returns the currently authenticated CMS administrator or 401."""

    authentication_classes = [CMSSessionAuthentication]
    permission_classes = [IsCMSAdmin]

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response(
            {
                "authenticated": True,
                "user": serialize_admin_user(request.user),
                "csrfToken": get_token(request),
            }
        )


class CMSChangePasswordView(APIView):
    """Allows the authenticated CMS administrator to change their password safely."""

    authentication_classes = [CMSSessionAuthentication]
    permission_classes = [IsCMSAdmin]

    def post(self, request):
        current_password = request.data.get("current_password") or ""
        new_password = request.data.get("new_password") or ""
        confirm_password = request.data.get("confirm_password") or ""

        if not current_password or not new_password:
            return Response(
                {"error": "Current password and new password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if confirm_password and new_password != confirm_password:
            return Response(
                {"error": "New password and confirmation do not match."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = request.user
        if not user.check_password(current_password):
            return Response(
                {"error": "Current password is incorrect."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            return Response(
                {"error": " ".join(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.set_password(new_password)
        user.save(update_fields=["password"])
        update_session_auth_hash(request, user)

        log_cms_activity(
            request,
            action="password_change",
            resource_type="auth",
            resource_id=str(user.id),
            resource_label=user.username,
            actor=user,
        )

        return Response(
            {
                "message": "Password updated successfully.",
                "csrfToken": get_token(request),
            }
        )
