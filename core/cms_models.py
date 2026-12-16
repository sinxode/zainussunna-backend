"""
CMS Data Models for Zainussunna Academy.
Extends the existing core app without duplicating Program, Faculty, Achievement,
GalleryItem, ContentPage, or Django's auth.User.
"""
import uuid
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone


class CMSTimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class AdminUserProfile(CMSTimeStampedModel):
    """
    Extensible administrator profile linked 1-to-1 with django.contrib.auth.User.
    Initially supports Super Admin, with Editor role ready for future expansion.
    """

    ROLE_CHOICES = [
        ("super_admin", "Super Admin"),
        ("editor", "Editor"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="cms_profile",
    )
    role = models.CharField(
        max_length=24, choices=ROLE_CHOICES, default="super_admin", db_index=True
    )
    display_name = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    last_login_at = models.DateTimeField(null=True, blank=True)
    last_login_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["user__username"]

    def __str__(self):
        return f"{self.display_name or self.user.username} ({self.role})"


class LoginAttempt(CMSTimeStampedModel):
    """Tracks failed CMS login attempts for rate limiting and temporary lockout."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    username = models.CharField(max_length=150, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True, db_index=True)
    failed_count = models.PositiveIntegerField(default=0)
    first_failed_at = models.DateTimeField(null=True, blank=True)
    last_failed_at = models.DateTimeField(null=True, blank=True)
    locked_until = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        unique_together = ["username", "ip_address"]
        indexes = [
            models.Index(fields=["username", "ip_address"]),
            models.Index(fields=["locked_until"]),
        ]

    def __str__(self):
        return f"{self.username} ({self.ip_address}) - {self.failed_count} fails"

    def is_locked(self):
        return bool(self.locked_until and self.locked_until > timezone.now())


class PageSection(CMSTimeStampedModel):
    """
    Structured sections belonging to a ContentPage.
    Supports separate 'draft' and 'published' stages so live content stays
    protected while drafts are edited.
    """

    STAGE_CHOICES = [
        ("draft", "Draft"),
        ("published", "Published"),
    ]

    SECTION_TYPES = [
        ("rich_text", "Rich Text"),
        ("image", "Image"),
        ("image_text", "Image with Text"),
        ("stats", "Statistics"),
        ("cards", "Cards"),
        ("faq", "FAQ"),
        ("cta", "Call to Action"),
        ("gallery", "Gallery"),
        ("video_embed", "Video Embed"),
        ("hero", "Page Header / Hero"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    page = models.ForeignKey(
        "core.ContentPage",
        on_delete=models.CASCADE,
        related_name="sections",
    )
    stage = models.CharField(
        max_length=16, choices=STAGE_CHOICES, default="draft", db_index=True
    )
    section_type = models.CharField(
        max_length=32, choices=SECTION_TYPES, default="rich_text"
    )
    title = models.CharField(max_length=200, blank=True)
    content = models.JSONField(default=dict, blank=True)
    display_order = models.PositiveIntegerField(default=0)
    is_visible = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_order", "created_at"]
        indexes = [
            models.Index(fields=["page", "stage", "display_order"]),
        ]

    def __str__(self):
        return f"{self.page.slug} [{self.stage}] - {self.section_type} ({self.display_order})"


class PageRevision(CMSTimeStampedModel):
    """Immutable historical snapshots of a ContentPage for audit and restoration."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    page = models.ForeignKey(
        "core.ContentPage",
        on_delete=models.CASCADE,
        related_name="revisions",
    )
    version_number = models.PositiveIntegerField()
    title = models.CharField(max_length=200)
    slug = models.SlugField()
    snapshot = models.JSONField(default=dict)
    change_note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="page_revisions",
    )
    is_published_snapshot = models.BooleanField(default=True)

    class Meta:
        ordering = ["-version_number", "-created_at"]
        unique_together = ["page", "version_number"]
        indexes = [
            models.Index(fields=["page", "-version_number"]),
        ]

    def __str__(self):
        return f"{self.page.slug} v{self.version_number}"


class HomepageConfig(CMSTimeStampedModel):
    """
    Homepage configuration supporting separate draft and published states.
    """

    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("published", "Published"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.SlugField(unique=True, default="default")
    status = models.CharField(
        max_length=16, choices=STATUS_CHOICES, default="published", db_index=True
    )
    version = models.PositiveIntegerField(default=1)
    draft_data = models.JSONField(default=dict, blank=True)
    published_data = models.JSONField(default=dict, blank=True)
    has_unpublished_changes = models.BooleanField(default=False)
    published_at = models.DateTimeField(null=True, blank=True)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="published_homepages",
    )

    class Meta:
        verbose_name = "Homepage Configuration"
        verbose_name_plural = "Homepage Configuration"

    def __str__(self):
        return f"Homepage ({self.status} v{self.version})"

    @staticmethod
    def default_payload():
        return {
            "hero": {
                "overline": "Empowering Future Scholars",
                "heading": "Shaping Minds through",
                "heading_highlight": "Structured Islamic Education",
                "subtitle": (
                    "Zainussunna Academy is committed to delivering a structured, "
                    "research-oriented Islamic curriculum designed for holistic student "
                    "excellence and spiritual growth."
                ),
                "image": "",
                "primary_button": {"label": "Start Your Journey", "url": "/admissions"},
                "secondary_button": {"label": "Our Mission", "url": "/about"},
            },
            "stats": [
                {"value": 50, "suffix": "+", "label": "Successful Alumni"},
                {"value": 20, "suffix": "+", "label": "Huffaz"},
                {"value": 8, "suffix": "+", "label": "Expert Tutors"},
                {"value": 15, "suffix": "+", "label": "Years of Legacy"},
            ],
            "about": {
                "overline": "Legacy of Learning",
                "heading": "Authentic Scholarship for the Modern Age",
                "description": (
                    "At Zainussunna Academy, we bridge the gap between traditional wisdom "
                    "and contemporary needs. Our curriculum is designed to create well-rounded "
                    "individuals who understand their heritage and are prepared for the future."
                ),
                "points": [
                    "Deep Rooted Spiritual Mentorship",
                    "Research Based Academic Excellence",
                ],
                "image": "",
                "button_label": "Discover Our Story",
                "button_url": "/about",
            },
            "features": {
                "overline": "Excellence",
                "heading": "Why Choose Zainussunna",
                "subtitle": "Our commitment to quality education is reflected in every aspect of our academy.",
                "items": [
                    {
                        "icon": "book-open",
                        "title": "Structured Mukhtasar based curriculum",
                        "description": "A systematic approach to learning core Islamic sciences through traditional texts.",
                    },
                    {
                        "icon": "search",
                        "title": "Research-oriented teaching approach",
                        "description": "Encouraging critical thinking and deep analysis in every subject of study.",
                    },
                    {
                        "icon": "sparkles",
                        "title": "Holistic student development",
                        "description": "Focusing on both academic brilliance and the spiritual growth of every learner.",
                    },
                    {
                        "icon": "school",
                        "title": "Student-friendly learning environment",
                        "description": "Modern campus facilities designed to provide comfort and focus during study.",
                    },
                ],
            },
            "programs_section": {
                "overline": "Curriculum",
                "heading": "Our Academic Paths",
                "featured_program_slugs": ["shareea", "thahfeez"],
                "featured_program_ids": [],
            },
            "cta": {
                "overline": "Begin Your Journey",
                "heading": "Join Our Scholarly Tradition",
                "description": (
                    "Admissions are now open for the upcoming academic session. "
                    "Take the first step towards excellence."
                ),
                "primary_button": {"label": "Apply for Admission", "url": "/admissions"},
                "secondary_button": {"label": "Explore Curriculum", "url": "/programs"},
            },
            "faculty_section": {
                "overline": "Mentorship",
                "heading": "Our Distinguished Faculty",
                "description": (
                    "Learn from highly qualified and responsible educators committed to "
                    "disciplined teaching and scholarly mentorship."
                ),
                "button_label": "Meet Entire Faculty",
                "button_url": "/faculty",
                "featured_limit": 3,
                "featured_faculty_ids": [],
            },
            "contact_strip": {
                "phone": "+91 90376 01403",
                "whatsapp_url": "https://wa.me/919037601403",
                "location_label": "Vadakkekkad",
                "location_url": "https://maps.app.goo.gl/tcLKkQi1e9d59TS7A",
            },
            "footer": {
                "description": (
                    "Nurturing authentic Islamic scholarship through structured learning "
                    "and scholarly mentorship. Shaping the scholars of tomorrow."
                ),
            },
            "section_order": [
                "hero",
                "stats",
                "about",
                "features",
                "programs",
                "events",
                "cta",
                "faculty",
                "contact_strip",
            ],
            "section_visibility": {
                "hero": True,
                "stats": True,
                "about": True,
                "features": True,
                "programs": True,
                "events": True,
                "cta": True,
                "faculty": True,
                "contact_strip": True,
            },
        }

    @transaction.atomic
    def publish(self, user=None):
        payload = self.draft_data or self.published_data or self.default_payload()
        self.published_data = payload
        self.draft_data = payload
        self.status = "published"
        self.has_unpublished_changes = False
        self.version = (self.version or 0) + 1
        self.published_at = timezone.now()
        if user and getattr(user, "is_authenticated", False):
            self.published_by = user
        self.save()
        return self


class Event(CMSTimeStampedModel):
    """Events, notices, academic dates, and announcements."""

    EVENT_TYPES = [
        ("event", "Event"),
        ("announcement", "Announcement"),
        ("academic_date", "Academic Date"),
        ("notice", "Notice"),
    ]

    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("published", "Published"),
        ("archived", "Archived"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    event_type = models.CharField(
        max_length=24, choices=EVENT_TYPES, default="event", db_index=True
    )
    summary = models.TextField(blank=True)
    description = models.TextField(blank=True)
    start_date = models.DateTimeField(db_index=True)
    end_date = models.DateTimeField(null=True, blank=True)
    location = models.CharField(max_length=255, blank=True)
    image = models.ImageField(upload_to="events/", null=True, blank=True)
    cta_label = models.CharField(max_length=80, blank=True)
    cta_url = models.CharField(max_length=500, blank=True)
    is_featured = models.BooleanField(default=False)
    status = models.CharField(
        max_length=16, choices=STATUS_CHOICES, default="draft", db_index=True
    )
    is_active = models.BooleanField(default=True, db_index=True)
    display_order = models.PositiveIntegerField(default=0)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["display_order", "-start_date"]
        indexes = [
            models.Index(fields=["status", "is_active", "start_date"]),
        ]

    def __str__(self):
        return f"{self.title} ({self.event_type})"

    def clean(self):
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date cannot be earlier than start date."})


class NavigationItem(CMSTimeStampedModel):
    """Header and footer navigation links managed by the CMS."""

    LOCATION_CHOICES = [
        ("header", "Header Navigation"),
        ("footer_explore", "Footer Explore"),
        ("footer_legal", "Footer Legal"),
    ]

    TARGET_CHOICES = [
        ("_self", "Same Tab"),
        ("_blank", "New Tab"),
    ]

    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("published", "Published"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    location = models.CharField(
        max_length=24, choices=LOCATION_CHOICES, default="header", db_index=True
    )
    label = models.CharField(max_length=100)
    url = models.CharField(max_length=500)
    target = models.CharField(max_length=10, choices=TARGET_CHOICES, default="_self")
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="children",
    )
    icon = models.CharField(max_length=60, blank=True)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)
    status = models.CharField(
        max_length=16, choices=STATUS_CHOICES, default="published", db_index=True
    )

    class Meta:
        ordering = ["location", "display_order", "label"]
        indexes = [
            models.Index(fields=["location", "status", "is_active", "display_order"]),
        ]

    def __str__(self):
        return f"[{self.location}] {self.label} -> {self.url}"


class MediaAsset(CMSTimeStampedModel):
    """Centralized media library records stored in the existing Django media storage."""

    MEDIA_TYPES = [
        ("image", "Image"),
        ("document", "Document"),
        ("video", "Video"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    file = models.FileField(upload_to="cms_media/%Y/%m/")
    media_type = models.CharField(
        max_length=20, choices=MEDIA_TYPES, default="image", db_index=True
    )
    mime_type = models.CharField(max_length=100, blank=True)
    file_size = models.PositiveBigIntegerField(default=0)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    alt_text = models.CharField(max_length=255, blank=True)
    caption = models.TextField(blank=True)
    folder = models.CharField(max_length=100, default="general", db_index=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_media_assets",
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["media_type", "folder", "-created_at"]),
        ]

    def __str__(self):
        return self.title


class SiteSettings(CMSTimeStampedModel):
    """Global website identity, contact, social, and footer settings."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.SlugField(unique=True, default="default")
    site_name = models.CharField(max_length=160, default="Zainussunna Academy")
    tagline = models.CharField(
        max_length=200, default="Academy Of Integrated Studies"
    )
    logo = models.ImageField(upload_to="cms_branding/", null=True, blank=True)
    favicon = models.ImageField(upload_to="cms_branding/", null=True, blank=True)
    contact_phone = models.CharField(max_length=40, default="+91 90376 01403")
    whatsapp_number = models.CharField(max_length=40, default="+91 90376 01403")
    contact_email = models.EmailField(default="info@zainussunna.com")
    address_line = models.CharField(
        max_length=255, default="Vadakkekkad, Thrissur, Kerala"
    )
    city_state = models.CharField(max_length=160, default="Thrissur, Kerala, India")
    map_embed_url = models.URLField(
        max_length=600,
        blank=True,
        default="https://www.google.com/maps?q=Nhamanghat%2C%20Vadakkekkad%2C%20Thrissur&output=embed",
    )
    map_link_url = models.URLField(
        max_length=600,
        blank=True,
        default="https://maps.app.goo.gl/tcLKkQi1e9d59TS7A",
    )
    working_hours = models.JSONField(default=list, blank=True)
    social_links = models.JSONField(default=dict, blank=True)
    footer_description = models.TextField(
        blank=True,
        default=(
            "Nurturing authentic Islamic scholarship through structured learning "
            "and scholarly mentorship. Shaping the scholars of tomorrow."
        ),
    )
    copyright_text = models.CharField(
        max_length=255,
        default="Zainussunna Academy. All rights reserved.",
    )
    admissions_open = models.BooleanField(default=True)
    announcement_bar = models.JSONField(default=dict, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_site_settings",
    )

    class Meta:
        verbose_name = "Site Settings"
        verbose_name_plural = "Site Settings"

    def __str__(self):
        return self.site_name


class SEOSettings(CMSTimeStampedModel):
    """Global and per-page SEO metadata configuration."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    page_key = models.SlugField(unique=True, default="global")
    page = models.OneToOneField(
        "core.ContentPage",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="seo_settings",
    )
    meta_title = models.CharField(max_length=200, blank=True)
    meta_description = models.TextField(blank=True)
    meta_keywords = models.CharField(max_length=350, blank=True)
    og_title = models.CharField(max_length=200, blank=True)
    og_description = models.TextField(blank=True)
    og_image = models.ImageField(upload_to="cms_seo/", null=True, blank=True)
    canonical_url = models.URLField(max_length=500, blank=True)
    robots_index = models.BooleanField(default=True)
    robots_follow = models.BooleanField(default=True)
    structured_data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["page_key"]
        verbose_name = "SEO Settings"
        verbose_name_plural = "SEO Settings"

    def __str__(self):
        return f"SEO: {self.page_key}"


class ActivityLog(CMSTimeStampedModel):
    """Immutable audit trail of CMS administrator actions."""

    ACTION_CHOICES = [
        ("login", "Login"),
        ("login_failed", "Failed Login"),
        ("logout", "Logout"),
        ("password_change", "Password Change"),
        ("create", "Create"),
        ("update", "Update"),
        ("publish", "Publish"),
        ("restore", "Restore Revision"),
        ("delete", "Delete"),
        ("upload", "Media Upload"),
        ("settings_update", "Settings Update"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cms_activity_logs",
    )
    actor_username = models.CharField(max_length=150, blank=True, db_index=True)
    action = models.CharField(max_length=32, choices=ACTION_CHOICES, db_index=True)
    resource_type = models.CharField(max_length=100, db_index=True)
    resource_id = models.CharField(max_length=100, blank=True)
    resource_label = models.CharField(max_length=255, blank=True)
    details = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["-created_at"]),
            models.Index(fields=["action", "-created_at"]),
            models.Index(fields=["resource_type", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.actor_username or 'system'} {self.action} {self.resource_type}"
