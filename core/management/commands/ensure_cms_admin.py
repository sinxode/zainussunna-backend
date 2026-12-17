import os
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from core.cms_models import AdminUserProfile, LoginAttempt


class Command(BaseCommand):
    """Ensure a CMS Super Admin exists from environment variables (idempotent)."""

    help = "Create or update CMS Super Admin account when CMS_BOOTSTRAP_ADMIN_* env vars are set."

    def handle(self, *args, **options):
        username = (os.environ.get("CMS_BOOTSTRAP_ADMIN_USERNAME") or "").strip()
        password = os.environ.get("CMS_BOOTSTRAP_ADMIN_PASSWORD") or ""
        email = (
            os.environ.get("CMS_BOOTSTRAP_ADMIN_EMAIL")
            or "admin@zainussunnaacademy.com"
        ).strip()

        if not username or not password:
            self.stdout.write("CMS bootstrap env vars not set; skipping ensure_cms_admin.")
            return

        User = get_user_model()
        user, created = User.objects.get_or_create(
            username=username,
            defaults={
                "email": email,
                "is_staff": True,
                "is_superuser": True,
                "is_active": True,
            },
        )
        if not created and email and not user.email:
            user.email = email
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        user.set_password(password)
        user.save()

        profile, _ = AdminUserProfile.objects.get_or_create(
            user=user,
            defaults={
                "role": "super_admin",
                "display_name": user.get_full_name() or user.username,
                "is_active": True,
            },
        )
        profile.role = "super_admin"
        profile.is_active = True
        profile.save(update_fields=["role", "is_active", "updated_at"])

        LoginAttempt.objects.filter(username=username.lower()).delete()
        self.stdout.write(
            f"CMS Super Admin ensured for username '{username}' (created={created})."
        )
