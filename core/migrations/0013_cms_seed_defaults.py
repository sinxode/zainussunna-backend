from django.db import migrations
from django.utils import timezone


SYSTEM_PAGE_SLUGS = {
    "about",
    "contact",
    "programs",
    "privacy-policy",
    "terms-conditions",
    "refund-policy",
    "shipping-policy",
}


def seed_cms_defaults(apps, schema_editor):
    User = apps.get_model("auth", "User")
    AdminUserProfile = apps.get_model("core", "AdminUserProfile")
    ContentPage = apps.get_model("core", "ContentPage")
    PageRevision = apps.get_model("core", "PageRevision")
    HomepageConfig = apps.get_model("core", "HomepageConfig")
    SiteSettings = apps.get_model("core", "SiteSettings")
    SEOSettings = apps.get_model("core", "SEOSettings")
    NavigationItem = apps.get_model("core", "NavigationItem")

    # 1. Sync existing superusers to AdminUserProfile
    for user in User.objects.filter(is_superuser=True):
        full_name = f"{user.first_name} {user.last_name}".strip()
        AdminUserProfile.objects.get_or_create(
            user=user,
            defaults={
                "role": "super_admin",
                "display_name": full_name or user.username,
                "is_active": user.is_active,
            },
        )

    # 2. Sync existing ContentPages status and create baseline revision
    for idx, page in enumerate(ContentPage.objects.all()):
        changed = False
        if page.is_published and page.status != "published":
            page.status = "published"
            page.published_at = page.published_at or page.updated_at or timezone.now()
            changed = True
        if page.slug in SYSTEM_PAGE_SLUGS and not page.is_system:
            page.is_system = True
            changed = True
        if page.display_order == 0:
            page.display_order = idx + 1
            changed = True
        if changed:
            page.save()

        if page.is_published and not PageRevision.objects.filter(page=page).exists():
            PageRevision.objects.create(
                page=page,
                version_number=page.version or 1,
                title=page.title,
                slug=page.slug,
                snapshot={
                    "title": page.title,
                    "slug": page.slug,
                    "subtitle": page.subtitle or "",
                    "introduction": page.introduction or "",
                    "meta_title": page.meta_title or "",
                    "meta_description": page.meta_description or "",
                    "content_blocks": page.content_blocks or [],
                    "sections": [],
                },
                change_note="Initial CMS migration baseline",
                is_published_snapshot=True,
            )

    # 3. Seed HomepageConfig if missing
    from core.cms_models import HomepageConfig as LiveHomepageConfig

    default_home = LiveHomepageConfig.default_payload()
    HomepageConfig.objects.get_or_create(
        key="default",
        defaults={
            "status": "published",
            "version": 1,
            "draft_data": default_home,
            "published_data": default_home,
            "has_unpublished_changes": False,
            "published_at": timezone.now(),
        },
    )

    # 4. Seed SiteSettings if missing
    SiteSettings.objects.get_or_create(
        key="default",
        defaults={
            "working_hours": [
                {"day": "Monday - Friday", "time": "8:00 AM - 6:00 PM"},
                {"day": "Saturday", "time": "8:00 AM - 1:00 PM"},
                {"day": "Sunday", "time": "Closed"},
            ],
            "social_links": {
                "facebook": "https://facebook.com/zainussunna_academy",
                "instagram": "https://instagram.com/zainussunna_academy",
                "youtube": "https://youtube.com/@zainussunnamedia",
            },
        },
    )

    # 5. Seed global SEOSettings if missing
    SEOSettings.objects.get_or_create(
        page_key="global",
        defaults={
            "meta_title": "Zainussunna Academy • Structured Islamic Education",
            "meta_description": (
                "Zainussunna Academy provides structured Islamic education with modern "
                "pedagogy. Enroll today for quality religious studies and academic excellence."
            ),
            "og_title": "Zainussunna Academy • Structured Islamic Education",
            "og_description": (
                "Providing structured Islamic education with modern pedagogy. "
                "Enroll today for quality religious studies and academic excellence."
            ),
            "robots_index": True,
            "robots_follow": True,
        },
    )

    # 6. Seed default navigation items if empty
    if not NavigationItem.objects.exists():
        header_items = [
            ("Home", "/", "home", 1),
            ("About", "/about", "info", 2),
            ("Programs", "/programs", "book-open", 3),
            ("Achievements", "/achievements", "award", 4),
            ("Gallery", "/gallery", "image", 5),
            ("Admissions", "/admissions", "graduation-cap", 6),
            ("Contact", "/contact", "phone", 7),
        ]
        for label, url, icon, order in header_items:
            NavigationItem.objects.create(
                location="header",
                label=label,
                url=url,
                icon=icon,
                display_order=order,
                is_active=True,
                status="published",
            )

        footer_explore = [
            ("About Academy", "/about", 1),
            ("Academic Programs", "/programs", 2),
            ("Our Faculty", "/faculty", 3),
            ("Admissions", "/admissions", 4),
        ]
        for label, url, order in footer_explore:
            NavigationItem.objects.create(
                location="footer_explore",
                label=label,
                url=url,
                display_order=order,
                is_active=True,
                status="published",
            )

        footer_legal = [
            ("Privacy Policy", "/privacy-policy", 1),
            ("Terms of Service", "/terms-conditions", 2),
        ]
        for label, url, order in footer_legal:
            NavigationItem.objects.create(
                location="footer_legal",
                label=label,
                url=url,
                display_order=order,
                is_active=True,
                status="published",
            )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0012_cms_foundation"),
    ]

    operations = [
        migrations.RunPython(seed_cms_defaults, noop_reverse),
    ]
