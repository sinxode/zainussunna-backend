"""
Serializers for Zainussunna Academy CMS (both public read-only and protected admin).
Includes controlled block validation, navigation cycle checks, SEO validation,
and server-side file upload validation.
"""
import os
import re
from django.utils.text import slugify
from rest_framework import serializers
from .models import Program, ContentPage, Achievement, GalleryItem, Faculty
from .cms_models import (
    PageSection,
    PageRevision,
    HomepageConfig,
    Event,
    NavigationItem,
    MediaAsset,
    SiteSettings,
    SEOSettings,
    ActivityLog,
)

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg"}
ALLOWED_DOC_EXTENSIONS = {".pdf", ".doc", ".docx"}
MAX_MEDIA_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB

SCRIPT_TAG_RE = re.compile(r"<\s*script[^>]*>.*?<\s*/\s*script\s*>", re.IGNORECASE | re.DOTALL)
EVENT_HANDLER_RE = re.compile(r"\son\w+\s*=\s*(['\"]).*?\1", re.IGNORECASE | re.DOTALL)
UNSAFE_URL_RE = re.compile(r"^\s*(javascript|vbscript|data:text/html)\s*:", re.IGNORECASE)


def sanitize_html_fragment(html):
    if not isinstance(html, str):
        return ""
    cleaned = SCRIPT_TAG_RE.sub("", html)
    cleaned = EVENT_HANDLER_RE.sub("", cleaned)
    return cleaned


def validate_safe_url(value, allow_relative=True):
    if not value:
        return value
    val = str(value).strip()
    if UNSAFE_URL_RE.match(val):
        raise serializers.ValidationError("Unsafe URL scheme is not allowed.")
    if allow_relative and (val.startswith("/") or val.startswith("#")):
        return val
    if val.startswith(("http://", "https://", "mailto:", "tel:")):
        return val
    raise serializers.ValidationError(
        "URL must start with '/', '#', 'http://', 'https://', 'mailto:', or 'tel:'."
    )


def validate_uploaded_image(value):
    if not value:
        return value
    if value.size > MAX_MEDIA_UPLOAD_BYTES:
        raise serializers.ValidationError("Image size must not exceed 10 MB.")
    ext = os.path.splitext(value.name or "")[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise serializers.ValidationError(
            f"Unsupported image format '{ext}'. Allowed: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}."
        )
    return value


def sanitize_section_content(section_type, content):
    if not isinstance(content, dict):
        return {}
    cleaned = dict(content)
    if section_type == "rich_text" and "html" in cleaned:
        cleaned["html"] = sanitize_html_fragment(cleaned["html"])
    if section_type == "image_text" and "body" in cleaned:
        cleaned["body"] = sanitize_html_fragment(cleaned["body"])
    for url_key in ("image", "url", "button_url", "video_url"):
        if cleaned.get(url_key):
            validate_safe_url(cleaned[url_key], allow_relative=True)
    return cleaned


class PageSectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PageSection
        fields = [
            "id",
            "page",
            "stage",
            "section_type",
            "title",
            "content",
            "display_order",
            "is_visible",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "page", "created_at", "updated_at"]

    def validate(self, attrs):
        stype = attrs.get("section_type", getattr(self.instance, "section_type", "rich_text"))
        if "content" in attrs:
            attrs["content"] = sanitize_section_content(stype, attrs["content"])
        return attrs


class PageRevisionSerializer(serializers.ModelSerializer):
    created_by_username = serializers.CharField(
        source="created_by.username", read_only=True, default=""
    )

    class Meta:
        model = PageRevision
        fields = [
            "id",
            "page",
            "version_number",
            "title",
            "slug",
            "snapshot",
            "change_note",
            "created_by",
            "created_by_username",
            "is_published_snapshot",
            "created_at",
        ]


class PublicPageSerializer(serializers.ModelSerializer):
    sections = serializers.SerializerMethodField()
    seo = serializers.SerializerMethodField()

    class Meta:
        model = ContentPage
        fields = [
            "id",
            "slug",
            "title",
            "subtitle",
            "introduction",
            "featured_image",
            "meta_title",
            "meta_description",
            "content_blocks",
            "sections",
            "seo",
            "version",
            "published_at",
            "updated_at",
        ]

    def get_sections(self, obj):
        qs = obj.sections.filter(stage="published", is_visible=True).order_by(
            "display_order", "created_at"
        )
        return PageSectionSerializer(qs, many=True).data

    def get_seo(self, obj):
        seo = getattr(obj, "seo_settings", None)
        if not seo:
            return None
        return SEOSettingsSerializer(seo, context=self.context).data


class AdminPageListSerializer(serializers.ModelSerializer):
    draft_title = serializers.SerializerMethodField()
    revisions_count = serializers.SerializerMethodField()
    seo_configured = serializers.SerializerMethodField()

    class Meta:
        model = ContentPage
        fields = [
            "id",
            "slug",
            "title",
            "draft_title",
            "status",
            "is_published",
            "has_unpublished_changes",
            "version",
            "is_system",
            "show_in_navigation",
            "display_order",
            "published_at",
            "updated_at",
            "revisions_count",
            "seo_configured",
        ]

    def get_draft_title(self, obj):
        if obj.draft_data and obj.draft_data.get("title"):
            return obj.draft_data["title"]
        return obj.title

    def get_revisions_count(self, obj):
        return obj.revisions.count()

    def get_seo_configured(self, obj):
        draft = obj.draft_data or {}
        return bool(
            obj.meta_title
            or obj.meta_description
            or draft.get("meta_title")
            or draft.get("meta_description")
        )


class AdminPageDetailSerializer(serializers.ModelSerializer):
    draft_sections = serializers.SerializerMethodField()
    published_sections = serializers.SerializerMethodField()
    revisions = PageRevisionSerializer(many=True, read_only=True)

    class Meta:
        model = ContentPage
        fields = [
            "id",
            "slug",
            "title",
            "subtitle",
            "introduction",
            "featured_image",
            "is_published",
            "status",
            "version",
            "meta_title",
            "meta_description",
            "content_blocks",
            "draft_data",
            "has_unpublished_changes",
            "published_at",
            "show_in_navigation",
            "display_order",
            "is_system",
            "visible_from",
            "visible_until",
            "draft_sections",
            "published_sections",
            "revisions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "version",
            "published_at",
            "is_system",
            "created_at",
            "updated_at",
        ]

    def get_draft_sections(self, obj):
        qs = obj.sections.filter(stage="draft").order_by("display_order", "created_at")
        if not qs.exists():
            qs = obj.sections.filter(stage="published").order_by("display_order", "created_at")
        return PageSectionSerializer(qs, many=True).data

    def get_published_sections(self, obj):
        qs = obj.sections.filter(stage="published").order_by("display_order", "created_at")
        return PageSectionSerializer(qs, many=True).data

    def validate_featured_image(self, value):
        return validate_uploaded_image(value)

    def validate_slug(self, value):
        slug = slugify(value)
        if not slug:
            raise serializers.ValidationError("A valid slug is required.")
        qs = ContentPage.objects.filter(slug=slug)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A page with this slug already exists.")
        return slug

    def create(self, validated_data):
        validated_data["is_published"] = False
        validated_data["status"] = "draft"
        if not validated_data.get("draft_data"):
            validated_data["draft_data"] = {
                "title": validated_data.get("title", ""),
                "subtitle": validated_data.get("subtitle", ""),
                "introduction": validated_data.get("introduction", ""),
                "meta_title": validated_data.get("meta_title", ""),
                "meta_description": validated_data.get("meta_description", ""),
                "content_blocks": validated_data.get("content_blocks", []),
            }
        validated_data["has_unpublished_changes"] = True
        return super().create(validated_data)

    def update(self, instance, validated_data):
        draft = dict(instance.draft_data or {})
        draft_fields = [
            "title",
            "subtitle",
            "introduction",
            "meta_title",
            "meta_description",
            "content_blocks",
        ]
        edited_draft = False
        for field in draft_fields:
            if field in validated_data:
                draft[field] = validated_data.pop(field)
                edited_draft = True

        for attr, val in validated_data.items():
            if attr in ("is_published", "status"):
                continue
            setattr(instance, attr, val)

        if edited_draft:
            instance.draft_data = draft
            instance.has_unpublished_changes = True

        if not instance.is_published:
            instance.title = draft.get("title", instance.title)
            instance.subtitle = draft.get("subtitle", instance.subtitle)
            instance.introduction = draft.get("introduction", instance.introduction)
            instance.meta_title = draft.get("meta_title", instance.meta_title)
            instance.meta_description = draft.get("meta_description", instance.meta_description)
            if "content_blocks" in draft:
                instance.content_blocks = draft["content_blocks"]

        instance.save()
        return instance


class HomepageConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = HomepageConfig
        fields = [
            "id",
            "key",
            "status",
            "version",
            "draft_data",
            "published_data",
            "has_unpublished_changes",
            "published_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "key",
            "version",
            "published_data",
            "published_at",
            "created_at",
            "updated_at",
        ]


class AdminProgramSerializer(serializers.ModelSerializer):
    class Meta:
        model = Program
        fields = [
            "id",
            "name",
            "slug",
            "subtitle",
            "short_description",
            "description",
            "image",
            "min_age",
            "max_age",
            "duration",
            "eligibility",
            "medium",
            "details",
            "is_active",
            "status",
            "display_order",
            "config",
            "features",
            "curriculum",
            "outcomes",
            "gallery",
            "faq",
            "meta_title",
            "meta_description",
            "created_at",
            "updated_at",
        ]

    def validate_image(self, value):
        return validate_uploaded_image(value)

    def validate_slug(self, value):
        slug = slugify(value)
        if not slug:
            raise serializers.ValidationError("A valid slug is required.")
        qs = Program.objects.filter(slug=slug)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A program with this slug already exists.")
        return slug

    def validate(self, attrs):
        min_age = attrs.get("min_age", getattr(self.instance, "min_age", 1))
        max_age = attrs.get("max_age", getattr(self.instance, "max_age", 100))
        if min_age > max_age:
            raise serializers.ValidationError({"min_age": "Min age cannot exceed max age."})
        return attrs


class AdminFacultySerializer(serializers.ModelSerializer):
    class Meta:
        model = Faculty
        fields = [
            "id",
            "name",
            "role",
            "qualification",
            "specialization",
            "bio",
            "photo",
            "phone",
            "email",
            "display_order",
            "status",
            "is_visible",
            "is_featured",
            "publish_status",
            "created_at",
            "updated_at",
        ]

    def validate_photo(self, value):
        return validate_uploaded_image(value)


class AdminAchievementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Achievement
        fields = [
            "id",
            "title",
            "description",
            "date",
            "category",
            "image",
            "is_visible",
            "is_featured",
            "status",
            "display_order",
            "created_at",
            "updated_at",
        ]

    def validate_image(self, value):
        return validate_uploaded_image(value)


class AdminGalleryItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = GalleryItem
        fields = [
            "id",
            "title",
            "image",
            "caption",
            "alt_text",
            "category",
            "date_taken",
            "display_order",
            "is_visible",
            "is_featured",
            "status",
            "created_at",
            "updated_at",
        ]

    def validate_image(self, value):
        return validate_uploaded_image(value)


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = [
            "id",
            "title",
            "slug",
            "event_type",
            "summary",
            "description",
            "start_date",
            "end_date",
            "location",
            "image",
            "cta_label",
            "cta_url",
            "is_featured",
            "status",
            "is_active",
            "display_order",
            "published_at",
            "created_at",
            "updated_at",
        ]

    def validate_image(self, value):
        return validate_uploaded_image(value)

    def validate_cta_url(self, value):
        return validate_safe_url(value, allow_relative=True)

    def validate_slug(self, value):
        slug = slugify(value)
        if not slug:
            raise serializers.ValidationError("A valid slug is required.")
        qs = Event.objects.filter(slug=slug)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("An event with this slug already exists.")
        return slug

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError(
                {"end_date": "End date cannot be earlier than start date."}
            )
        return attrs


class NavigationItemSerializer(serializers.ModelSerializer):
    parent_label = serializers.CharField(source="parent.label", read_only=True, default="")

    class Meta:
        model = NavigationItem
        fields = [
            "id",
            "location",
            "label",
            "url",
            "target",
            "parent",
            "parent_label",
            "icon",
            "display_order",
            "is_active",
            "status",
            "created_at",
            "updated_at",
        ]

    def validate_url(self, value):
        return validate_safe_url(value, allow_relative=True)

    def validate(self, attrs):
        parent = attrs.get("parent", getattr(self.instance, "parent", None))
        location = attrs.get("location", getattr(self.instance, "location", "header"))

        if parent is not None:
            if self.instance and parent.id == self.instance.id:
                raise serializers.ValidationError({"parent": "A menu item cannot be its own parent."})
            if parent.location != location:
                raise serializers.ValidationError(
                    {"parent": "Parent menu item must belong to the same navigation location."}
                )
            # Detect circular parent chains
            cursor = parent
            visited = {self.instance.id} if self.instance else set()
            while cursor is not None:
                if cursor.id in visited:
                    raise serializers.ValidationError(
                        {"parent": "Circular navigation hierarchy is not allowed."}
                    )
                visited.add(cursor.id)
                cursor = cursor.parent
        return attrs


class MediaAssetSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()
    uploaded_by_username = serializers.CharField(
        source="uploaded_by.username", read_only=True, default=""
    )

    class Meta:
        model = MediaAsset
        fields = [
            "id",
            "title",
            "file",
            "url",
            "media_type",
            "mime_type",
            "file_size",
            "width",
            "height",
            "alt_text",
            "caption",
            "folder",
            "uploaded_by",
            "uploaded_by_username",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "mime_type",
            "file_size",
            "width",
            "height",
            "uploaded_by",
            "is_active",
            "created_at",
            "updated_at",
        ]

    def get_url(self, obj):
        if not obj.file:
            return None
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.file.url)
        return obj.file.url

    def validate_file(self, value):
        if value.size > MAX_MEDIA_UPLOAD_BYTES:
            raise serializers.ValidationError("File size must not exceed 10 MB.")
        ext = os.path.splitext(value.name or "")[1].lower()
        if ext not in ALLOWED_IMAGE_EXTENSIONS and ext not in ALLOWED_DOC_EXTENSIONS:
            raise serializers.ValidationError(
                f"Unsupported file type '{ext}'. Allowed: images and PDF/Word documents."
            )
        return value


class SiteSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = SiteSettings
        fields = [
            "id",
            "key",
            "site_name",
            "tagline",
            "logo",
            "favicon",
            "contact_phone",
            "whatsapp_number",
            "contact_email",
            "address_line",
            "city_state",
            "map_embed_url",
            "map_link_url",
            "working_hours",
            "social_links",
            "footer_description",
            "copyright_text",
            "admissions_open",
            "announcement_bar",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "key", "created_at", "updated_at"]

    def validate_logo(self, value):
        return validate_uploaded_image(value)

    def validate_favicon(self, value):
        return validate_uploaded_image(value)


class SEOSettingsSerializer(serializers.ModelSerializer):
    page_slug = serializers.CharField(source="page.slug", read_only=True, default="")

    class Meta:
        model = SEOSettings
        fields = [
            "id",
            "page_key",
            "page",
            "page_slug",
            "meta_title",
            "meta_description",
            "meta_keywords",
            "og_title",
            "og_description",
            "og_image",
            "canonical_url",
            "robots_index",
            "robots_follow",
            "structured_data",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_og_image(self, value):
        return validate_uploaded_image(value)

    def validate_meta_title(self, value):
        if value and len(value) > 200:
            raise serializers.ValidationError("Meta title must not exceed 200 characters.")
        return value

    def validate_meta_description(self, value):
        if value and len(value) > 500:
            raise serializers.ValidationError("Meta description must not exceed 500 characters.")
        return value


class ActivityLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = ActivityLog
        fields = [
            "id",
            "actor_username",
            "action",
            "resource_type",
            "resource_id",
            "resource_label",
            "details",
            "ip_address",
            "created_at",
        ]
