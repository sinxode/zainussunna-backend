"""
CMS API Views (Public read-only published endpoints + Protected Admin CRUD/Publishing endpoints).
"""
import json
import os
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import filters, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from django_filters.rest_framework import DjangoFilterBackend

from .models import Program, ContentPage, Achievement, GalleryItem, Faculty, Enquiry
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
from .cms_permissions import CMSSessionAuthentication, IsCMSAdmin, log_cms_activity
from .cms_serializers import (
    PageSectionSerializer,
    PageRevisionSerializer,
    PublicPageSerializer,
    AdminPageListSerializer,
    AdminPageDetailSerializer,
    HomepageConfigSerializer,
    AdminProgramSerializer,
    AdminFacultySerializer,
    AdminAchievementSerializer,
    AdminGalleryItemSerializer,
    EventSerializer,
    NavigationItemSerializer,
    MediaAssetSerializer,
    SiteSettingsSerializer,
    SEOSettingsSerializer,
    ActivityLogSerializer,
    sanitize_section_content,
    validate_uploaded_image,
)


def _extract_media_metadata(uploaded):
    extra = {}
    if not uploaded:
        return extra
    extra["file_size"] = uploaded.size
    extra["mime_type"] = getattr(uploaded, "content_type", "") or ""
    ext = os.path.splitext(uploaded.name or "")[1].lower()
    if ext in {".pdf", ".doc", ".docx"}:
        extra["media_type"] = "document"
        extra["width"] = None
        extra["height"] = None
    else:
        extra["media_type"] = "image"
        try:
            from PIL import Image

            uploaded.seek(0)
            img = Image.open(uploaded)
            extra["width"], extra["height"] = img.size
            uploaded.seek(0)
        except Exception:
            pass
    return extra


def _find_media_references(asset):
    """Return a list of CMS resources referencing the given MediaAsset file URL or filename."""
    if not asset or not asset.file:
        return []
    needle = asset.file.name
    url_needle = asset.file.url
    refs = []

    for page in ContentPage.objects.all():
        hay = json.dumps(
            {
                "draft": page.draft_data,
                "blocks": page.content_blocks,
                "img": page.featured_image.name if page.featured_image else "",
            }
        )
        if needle in hay or url_needle in hay:
            refs.append({"type": "page", "id": str(page.id), "label": page.title})

    for sec in PageSection.objects.select_related("page").all():
        hay = json.dumps(sec.content or {})
        if needle in hay or url_needle in hay:
            refs.append(
                {
                    "type": "page_section",
                    "id": str(sec.page_id),
                    "label": f"{sec.page.title} ({sec.title or sec.section_type})",
                }
            )

    hp = HomepageConfig.objects.filter(key="default").first()
    if hp:
        hay = json.dumps({"draft": hp.draft_data, "pub": hp.published_data})
        if needle in hay or url_needle in hay:
            refs.append({"type": "homepage", "id": str(hp.id), "label": "Homepage"})

    for seo in SEOSettings.objects.all():
        if seo.og_image and (needle in seo.og_image.name or url_needle in seo.og_image.url):
            refs.append({"type": "seo", "id": str(seo.id), "label": f"SEO: {seo.page_key}"})

    site = SiteSettings.objects.filter(key="default").first()
    if site:
        if (site.logo and needle in site.logo.name) or (site.favicon and needle in site.favicon.name):
            refs.append({"type": "site_settings", "id": str(site.id), "label": "Website Settings"})

    return refs


# ==============================================================================
# PUBLIC CMS ENDPOINTS (PUBLISHED CONTENT ONLY)
# ==============================================================================


class PublicHomepageView(APIView):
    """Returns published homepage configuration only (never draft_data)."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        config = HomepageConfig.objects.filter(key="default").first()
        if not config:
            res = Response(
                {
                    "version": 1,
                    "published_at": None,
                    "data": HomepageConfig.default_payload(),
                }
            )
        else:
            res = Response(
                {
                    "version": config.version,
                    "published_at": config.published_at,
                    "data": config.published_data or HomepageConfig.default_payload(),
                }
            )
        res["Cache-Control"] = "public, max-age=30, must-revalidate"
        return res


class PublicPageViewSet(viewsets.ReadOnlyModelViewSet):
    """Public published pages with published PageSections."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    serializer_class = PublicPageSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return ContentPage.objects.filter(is_published=True, status="published").order_by(
            "display_order", "title"
        )


class PublicEventViewSet(viewsets.ReadOnlyModelViewSet):
    """Public published & active events and announcements."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    serializer_class = EventSerializer
    lookup_field = "slug"
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ["event_type", "is_featured"]
    search_fields = ["title", "summary", "location"]

    def get_queryset(self):
        return Event.objects.filter(status="published", is_active=True).order_by(
            "display_order", "-start_date"
        )


class PublicNavigationView(APIView):
    """Public published navigation items grouped by location."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        location = request.query_params.get("location")
        qs = NavigationItem.objects.filter(status="published", is_active=True).order_by(
            "display_order", "label"
        )
        if location:
            qs = qs.filter(location=location)
            return Response(NavigationItemSerializer(qs, many=True).data)

        grouped = {
            "header": NavigationItemSerializer(qs.filter(location="header"), many=True).data,
            "footer_explore": NavigationItemSerializer(
                qs.filter(location="footer_explore"), many=True
            ).data,
            "footer_legal": NavigationItemSerializer(
                qs.filter(location="footer_legal"), many=True
            ).data,
        }
        return Response(grouped)


class PublicSiteSettingsView(APIView):
    """Public website settings."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        settings_obj = SiteSettings.objects.filter(key="default").first()
        if not settings_obj:
            settings_obj = SiteSettings.objects.create(key="default")
        return Response(
            SiteSettingsSerializer(settings_obj, context={"request": request}).data
        )


class PublicSEOView(APIView):
    """Public global + page-specific SEO configuration."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        page_key = request.query_params.get("page_key", "global")
        global_seo = SEOSettings.objects.filter(page_key="global").first()
        target_seo = (
            SEOSettings.objects.filter(page_key=page_key).first()
            if page_key != "global"
            else global_seo
        )
        return Response(
            {
                "global": SEOSettingsSerializer(
                    global_seo, context={"request": request}
                ).data
                if global_seo
                else None,
                "page": SEOSettingsSerializer(
                    target_seo, context={"request": request}
                ).data
                if target_seo
                else None,
            }
        )


PREVIEW_TOKEN_SALT = "zainussunna-cms-preview"
PREVIEW_TOKEN_MAX_AGE_SECONDS = 900  # 15 minutes


class AdminPreviewTokenView(APIView):
    """Generates a short-lived signed preview token for an authenticated CMS admin."""

    authentication_classes = [CMSSessionAuthentication]
    permission_classes = [IsCMSAdmin]

    def post(self, request):
        resource_type = request.data.get("resource_type", "homepage")
        resource_id = str(request.data.get("resource_id") or "")
        if resource_type not in ("homepage", "page"):
            return Response(
                {"error": "Unsupported preview resource_type."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        signer = TimestampSigner(salt=PREVIEW_TOKEN_SALT)
        payload = json.dumps({"type": resource_type, "id": resource_id})
        token = signer.sign(payload)

        preview_path = "/"
        if resource_type == "page" and resource_id:
            page = get_object_or_404(ContentPage, id=resource_id)
            preview_path = f"/{page.slug}"

        return Response(
            {
                "token": token,
                "expires_in": PREVIEW_TOKEN_MAX_AGE_SECONDS,
                "preview_path": f"{preview_path}?preview_token={token}",
            }
        )


class PublicPreviewResolveView(APIView):
    """Resolves a valid, unexpired signed preview token to draft content."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        token = request.query_params.get("token", "").strip()
        if not token:
            return Response(
                {"error": "Preview token is required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        signer = TimestampSigner(salt=PREVIEW_TOKEN_SALT)
        try:
            raw = signer.unsign(token, max_age=PREVIEW_TOKEN_MAX_AGE_SECONDS)
            info = json.loads(raw)
        except SignatureExpired:
            return Response(
                {"error": "Preview link has expired. Please generate a new preview from Admin."},
                status=status.HTTP_403_FORBIDDEN,
            )
        except (BadSignature, ValueError, TypeError):
            return Response(
                {"error": "Invalid preview token."},
                status=status.HTTP_403_FORBIDDEN,
            )

        rtype = info.get("type")
        rid = info.get("id")

        if rtype == "homepage":
            config = HomepageConfig.objects.filter(key="default").first()
            data = (
                (config.draft_data or config.published_data)
                if config
                else HomepageConfig.default_payload()
            )
            res = Response({"resource_type": "homepage", "is_preview": True, "data": data})
            res["Cache-Control"] = "no-store"
            return res

        if rtype == "page" and rid:
            page = get_object_or_404(ContentPage, id=rid)
            draft = page.draft_data or {}
            sections_qs = page.sections.filter(stage="draft").order_by("display_order", "created_at")
            if not sections_qs.exists():
                sections_qs = page.sections.filter(stage="published").order_by(
                    "display_order", "created_at"
                )
            res = Response(
                {
                    "resource_type": "page",
                    "is_preview": True,
                    "data": {
                        "id": str(page.id),
                        "slug": page.slug,
                        "title": draft.get("title", page.title),
                        "subtitle": draft.get("subtitle", page.subtitle),
                        "introduction": draft.get("introduction", page.introduction),
                        "featured_image": page.featured_image.url if page.featured_image else None,
                        "meta_title": draft.get("meta_title", page.meta_title),
                        "meta_description": draft.get("meta_description", page.meta_description),
                        "content_blocks": draft.get("content_blocks", page.content_blocks),
                        "sections": PageSectionSerializer(sections_qs, many=True).data,
                    },
                }
            )
            res["Cache-Control"] = "no-store"
            return res

        return Response({"error": "Invalid preview target."}, status=status.HTTP_404_NOT_FOUND)


class PublicSitemapView(APIView):
    """Returns canonical published URLs for sitemap generation & SEO tools."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        urls = [
            {"loc": "/", "type": "homepage", "lastmod": None},
            {"loc": "/admissions", "type": "core", "lastmod": None},
            {"loc": "/faculty", "type": "core", "lastmod": None},
            {"loc": "/achievements", "type": "core", "lastmod": None},
            {"loc": "/gallery", "type": "core", "lastmod": None},
        ]
        for page in ContentPage.objects.filter(is_published=True, status="published"):
            seo = getattr(page, "seo_settings", None)
            if seo and not seo.robots_index:
                continue
            urls.append(
                {
                    "loc": f"/{page.slug}",
                    "type": "page",
                    "lastmod": (page.updated_at or page.published_at),
                }
            )
        for prog in Program.objects.filter(is_active=True, status="published"):
            urls.append(
                {
                    "loc": f"/programs?program={prog.slug}",
                    "type": "program",
                    "lastmod": prog.updated_at,
                }
            )
        for event in Event.objects.filter(status="published", is_active=True):
            urls.append(
                {
                    "loc": f"/events/{event.slug}",
                    "type": "event",
                    "lastmod": event.updated_at,
                }
            )
        return Response({"count": len(urls), "urls": urls})


# ==============================================================================
# PROTECTED ADMIN CMS ENDPOINTS
# ==============================================================================


class AdminCMSMixin:
    authentication_classes = [CMSSessionAuthentication]
    permission_classes = [IsCMSAdmin]


class AdminOverviewView(AdminCMSMixin, APIView):
    """Live overview counts and recent activity for the CMS Dashboard."""

    def get(self, request):
        recent_activity = ActivityLog.objects.all()[:10]
        return Response(
            {
                "counts": {
                    "pages_total": ContentPage.objects.count(),
                    "pages_published": ContentPage.objects.filter(
                        is_published=True, status="published"
                    ).count(),
                    "pages_drafts": ContentPage.objects.filter(status="draft").count(),
                    "programs_active": Program.objects.filter(is_active=True).count(),
                    "programs_total": Program.objects.count(),
                    "faculty_active": Faculty.objects.filter(status="active").count(),
                    "achievements_total": Achievement.objects.count(),
                    "gallery_total": GalleryItem.objects.count(),
                    "events_published": Event.objects.filter(
                        status="published", is_active=True
                    ).count(),
                    "events_total": Event.objects.count(),
                    "media_total": MediaAsset.objects.filter(is_active=True).count(),
                    "enquiries_new": Enquiry.objects.filter(status="new").count(),
                },
                "recent_activity": ActivityLogSerializer(recent_activity, many=True).data,
            }
        )


class AdminHomepageView(AdminCMSMixin, APIView):
    """Manage Homepage draft_data and publish atomically."""

    def _get_or_create_config(self):
        config, _ = HomepageConfig.objects.get_or_create(
            key="default",
            defaults={
                "status": "published",
                "draft_data": HomepageConfig.default_payload(),
                "published_data": HomepageConfig.default_payload(),
            },
        )
        return config

    def get(self, request):
        config = self._get_or_create_config()
        return Response(HomepageConfigSerializer(config).data)

    def patch(self, request):
        config = self._get_or_create_config()
        draft_data = request.data.get("draft_data")
        if not isinstance(draft_data, dict):
            return Response(
                {"error": "draft_data must be an object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        config.draft_data = draft_data
        config.has_unpublished_changes = draft_data != (config.published_data or {})
        config.save(update_fields=["draft_data", "has_unpublished_changes", "updated_at"])

        log_cms_activity(
            request,
            action="update",
            resource_type="homepage",
            resource_id=str(config.id),
            resource_label="Homepage Draft",
            details={"sections_updated": list(draft_data.keys())},
        )
        return Response(HomepageConfigSerializer(config).data)


class AdminHomepagePublishView(AdminCMSMixin, APIView):
    def post(self, request):
        config, _ = HomepageConfig.objects.get_or_create(
            key="default",
            defaults={
                "draft_data": HomepageConfig.default_payload(),
                "published_data": HomepageConfig.default_payload(),
            },
        )
        config.publish(user=request.user)
        log_cms_activity(
            request,
            action="publish",
            resource_type="homepage",
            resource_id=str(config.id),
            resource_label=f"Homepage v{config.version}",
            details={"version": config.version},
        )
        return Response(HomepageConfigSerializer(config).data)


class AdminHomepageDiscardView(AdminCMSMixin, APIView):
    def post(self, request):
        config = get_object_or_404(HomepageConfig, key="default")
        config.draft_data = config.published_data or HomepageConfig.default_payload()
        config.has_unpublished_changes = False
        config.save(update_fields=["draft_data", "has_unpublished_changes", "updated_at"])
        return Response(HomepageConfigSerializer(config).data)


class AdminPageViewSet(AdminCMSMixin, viewsets.ModelViewSet):
    """Protected Pages CRUD with draft/published separation, sections, and revisions."""

    queryset = ContentPage.objects.all().order_by("display_order", "title")
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["status", "is_published", "show_in_navigation"]
    search_fields = ["title", "slug", "meta_title"]
    ordering_fields = ["display_order", "title", "updated_at"]

    def get_serializer_class(self):
        if self.action == "list":
            return AdminPageListSerializer
        return AdminPageDetailSerializer

    def perform_create(self, serializer):
        page = serializer.save()
        log_cms_activity(
            self.request,
            action="create",
            resource_type="page",
            resource_id=str(page.id),
            resource_label=page.title,
            details={"slug": page.slug},
        )

    def perform_update(self, serializer):
        page = serializer.save()
        log_cms_activity(
            self.request,
            action="update",
            resource_type="page",
            resource_id=str(page.id),
            resource_label=page.title,
            details={"slug": page.slug, "stage": "draft"},
        )

    def destroy(self, request, *args, **kwargs):
        page = self.get_object()
        if page.is_system:
            return Response(
                {"error": "System pages cannot be deleted. Unpublish or edit instead."},
                status=status.HTTP_409_CONFLICT,
            )
        label = page.title
        pid = str(page.id)
        page.delete()
        log_cms_activity(
            request,
            action="delete",
            resource_type="page",
            resource_id=pid,
            resource_label=label,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        page = self.get_object()
        note = (request.data.get("change_note") or "").strip()
        revision = page.publish(user=request.user, change_note=note)
        log_cms_activity(
            request,
            action="publish",
            resource_type="page",
            resource_id=str(page.id),
            resource_label=page.title,
            details={"version": revision.version_number, "slug": page.slug},
        )
        return Response(
            {
                "page": AdminPageDetailSerializer(page, context={"request": request}).data,
                "revision": PageRevisionSerializer(revision).data,
            }
        )

    @action(detail=True, methods=["post"])
    def unpublish(self, request, pk=None):
        page = self.get_object()
        page.is_published = False
        page.status = "draft"
        page.save(update_fields=["is_published", "status", "updated_at"])
        log_cms_activity(
            request,
            action="update",
            resource_type="page",
            resource_id=str(page.id),
            resource_label=page.title,
            details={"status": "draft"},
        )
        return Response(AdminPageDetailSerializer(page, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="discard-draft")
    def discard_draft(self, request, pk=None):
        page = self.get_object()
        with transaction.atomic():
            page.draft_data = {
                "title": page.title,
                "subtitle": page.subtitle,
                "introduction": page.introduction,
                "meta_title": page.meta_title,
                "meta_description": page.meta_description,
                "content_blocks": page.content_blocks,
                "sections_managed": True,
            }
            page.has_unpublished_changes = False
            page.sections.filter(stage="draft").delete()
            for sec in page.sections.filter(stage="published").order_by("display_order"):
                PageSection.objects.create(
                    page=page,
                    stage="draft",
                    section_type=sec.section_type,
                    title=sec.title,
                    content=sec.content,
                    display_order=sec.display_order,
                    is_visible=sec.is_visible,
                )
            page.save(update_fields=["draft_data", "has_unpublished_changes", "updated_at"])
        return Response(AdminPageDetailSerializer(page, context={"request": request}).data)

    @action(detail=True, methods=["get", "put"], url_path="sections")
    def sections(self, request, pk=None):
        page = self.get_object()
        if request.method == "GET":
            qs = page.sections.filter(stage="draft").order_by("display_order", "created_at")
            if not qs.exists():
                qs = page.sections.filter(stage="published").order_by(
                    "display_order", "created_at"
                )
            return Response(PageSectionSerializer(qs, many=True).data)

        sections_payload = request.data.get("sections", [])
        if not isinstance(sections_payload, list):
            return Response(
                {"error": "sections must be a list."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        valid_types = {choice[0] for choice in PageSection.SECTION_TYPES}
        with transaction.atomic():
            page.sections.filter(stage="draft").delete()
            created = []
            for idx, item in enumerate(sections_payload):
                stype = item.get("section_type", "rich_text")
                if stype not in valid_types:
                    stype = "rich_text"
                sanitized = sanitize_section_content(stype, item.get("content", {}))
                sec = PageSection.objects.create(
                    page=page,
                    stage="draft",
                    section_type=stype,
                    title=str(item.get("title", ""))[:200],
                    content=sanitized,
                    display_order=int(item.get("display_order", idx)),
                    is_visible=bool(item.get("is_visible", True)),
                )
                created.append(sec)

            draft = dict(page.draft_data or {})
            draft["sections_managed"] = True
            page.draft_data = draft
            page.has_unpublished_changes = True
            page.save(update_fields=["draft_data", "has_unpublished_changes", "updated_at"])

        log_cms_activity(
            request,
            action="update",
            resource_type="page_sections",
            resource_id=str(page.id),
            resource_label=page.title,
            details={"section_count": len(created)},
        )
        return Response(PageSectionSerializer(created, many=True).data)

    @action(detail=True, methods=["get"])
    def revisions(self, request, pk=None):
        page = self.get_object()
        qs = page.revisions.order_by("-version_number")
        return Response(PageRevisionSerializer(qs, many=True).data)

    @action(detail=True, methods=["post"], url_path="restore-revision")
    def restore_revision(self, request, pk=None):
        page = self.get_object()
        revision_id = request.data.get("revision_id")
        publish_now = bool(request.data.get("publish_immediately", False))
        revision = get_object_or_404(PageRevision, id=revision_id, page=page)
        page.restore_revision(revision, user=request.user, publish_immediately=publish_now)
        log_cms_activity(
            request,
            action="restore",
            resource_type="page",
            resource_id=str(page.id),
            resource_label=page.title,
            details={
                "restored_version": revision.version_number,
                "published_immediately": publish_now,
            },
        )
        return Response(AdminPageDetailSerializer(page, context={"request": request}).data)


class AdminProgramViewSet(AdminCMSMixin, viewsets.ModelViewSet):
    queryset = Program.objects.all().order_by("display_order", "name")
    serializer_class = AdminProgramSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["is_active", "status"]
    search_fields = ["name", "slug", "subtitle", "short_description"]
    ordering_fields = ["display_order", "name", "created_at", "updated_at"]

    def perform_create(self, serializer):
        obj = serializer.save()
        log_cms_activity(
            self.request,
            action="create",
            resource_type="program",
            resource_id=str(obj.id),
            resource_label=obj.name,
        )

    def perform_update(self, serializer):
        obj = serializer.save()
        log_cms_activity(
            self.request,
            action="update",
            resource_type="program",
            resource_id=str(obj.id),
            resource_label=obj.name,
        )

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        oid = str(obj.id)
        name = obj.name
        try:
            obj.delete()
        except ProtectedError:
            return Response(
                {
                    "error": (
                        f"'{name}' cannot be deleted because existing admissions or "
                        "students reference it. Set it inactive instead."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )
        log_cms_activity(
            request,
            action="delete",
            resource_type="program",
            resource_id=oid,
            resource_label=name,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["post"])
    def reorder(self, request):
        items = request.data.get("items", [])
        if not isinstance(items, list):
            return Response({"error": "items list is required"}, status=400)
        with transaction.atomic():
            for entry in items:
                if "id" in entry and "display_order" in entry:
                    Program.objects.filter(id=entry["id"]).update(
                        display_order=int(entry["display_order"])
                    )
        log_cms_activity(
            request,
            action="update",
            resource_type="program",
            resource_label="Reordered Programs",
            details={"count": len(items)},
        )
        return Response({"status": "reordered"})


class AdminFacultyViewSet(AdminCMSMixin, viewsets.ModelViewSet):
    queryset = Faculty.objects.all().order_by("display_order", "name")
    serializer_class = AdminFacultySerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["status", "is_visible", "is_featured", "publish_status"]
    search_fields = ["name", "role", "qualification", "specialization"]
    ordering_fields = ["display_order", "name", "created_at"]

    def perform_create(self, serializer):
        obj = serializer.save()
        log_cms_activity(
            self.request,
            action="create",
            resource_type="faculty",
            resource_id=str(obj.id),
            resource_label=obj.name,
        )

    def perform_update(self, serializer):
        obj = serializer.save()
        log_cms_activity(
            self.request,
            action="update",
            resource_type="faculty",
            resource_id=str(obj.id),
            resource_label=obj.name,
        )

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        oid = str(obj.id)
        name = obj.name
        try:
            obj.delete()
        except ProtectedError:
            return Response(
                {
                    "error": (
                        f"'{name}' cannot be deleted because academic classes reference "
                        "this faculty member. Hide or mark inactive instead."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )
        log_cms_activity(
            request,
            action="delete",
            resource_type="faculty",
            resource_id=oid,
            resource_label=name,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["post"])
    def reorder(self, request):
        items = request.data.get("items", [])
        if not isinstance(items, list):
            return Response({"error": "items list is required"}, status=400)
        with transaction.atomic():
            for entry in items:
                if "id" in entry and "display_order" in entry:
                    Faculty.objects.filter(id=entry["id"]).update(
                        display_order=int(entry["display_order"])
                    )
        return Response({"status": "reordered"})


class AdminAchievementViewSet(AdminCMSMixin, viewsets.ModelViewSet):
    queryset = Achievement.objects.all().order_by("display_order", "-date")
    serializer_class = AdminAchievementSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["category", "is_visible", "is_featured", "status"]
    search_fields = ["title", "description"]
    ordering_fields = ["display_order", "date", "title", "created_at"]

    def perform_create(self, serializer):
        obj = serializer.save()
        log_cms_activity(
            self.request,
            action="create",
            resource_type="achievement",
            resource_id=str(obj.id),
            resource_label=obj.title,
        )

    def perform_update(self, serializer):
        obj = serializer.save()
        log_cms_activity(
            self.request,
            action="update",
            resource_type="achievement",
            resource_id=str(obj.id),
            resource_label=obj.title,
        )

    def perform_destroy(self, instance):
        oid, label = str(instance.id), instance.title
        instance.delete()
        log_cms_activity(
            self.request,
            action="delete",
            resource_type="achievement",
            resource_id=oid,
            resource_label=label,
        )


class AdminGalleryViewSet(AdminCMSMixin, viewsets.ModelViewSet):
    queryset = GalleryItem.objects.all().order_by("display_order", "-created_at")
    serializer_class = AdminGalleryItemSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["category", "is_visible", "is_featured", "status"]
    search_fields = ["title", "caption", "alt_text"]
    ordering_fields = ["display_order", "created_at", "title"]

    def perform_create(self, serializer):
        obj = serializer.save()
        log_cms_activity(
            self.request,
            action="create",
            resource_type="gallery",
            resource_id=str(obj.id),
            resource_label=obj.title or "Gallery Item",
        )

    def perform_update(self, serializer):
        obj = serializer.save()
        log_cms_activity(
            self.request,
            action="update",
            resource_type="gallery",
            resource_id=str(obj.id),
            resource_label=obj.title or "Gallery Item",
        )

    def perform_destroy(self, instance):
        oid, label = str(instance.id), instance.title or "Gallery Item"
        instance.delete()
        log_cms_activity(
            self.request,
            action="delete",
            resource_type="gallery",
            resource_id=oid,
            resource_label=label,
        )

    @action(detail=False, methods=["post"], url_path="bulk-upload")
    def bulk_upload(self, request):
        files = request.FILES.getlist("images") or request.FILES.getlist("files")
        if not files:
            return Response(
                {"error": "Please select at least one image file."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        category = request.data.get("category", "campus")
        status_val = request.data.get("status", "published")
        is_visible = str(request.data.get("is_visible", "true")).lower() in ("true", "1", "yes")

        for f in files:
            validate_uploaded_image(f)

        created_items = []
        base_order = GalleryItem.objects.count()
        with transaction.atomic():
            for idx, f in enumerate(files):
                default_title = os.path.splitext(f.name or "")[0].replace("_", " ").replace("-", " ").strip()
                item = GalleryItem.objects.create(
                    title=default_title[:200] or f"Gallery Photo {idx + 1}",
                    image=f,
                    category=category,
                    status=status_val if status_val in ("draft", "published") else "published",
                    is_visible=is_visible,
                    display_order=base_order + idx + 1,
                )
                created_items.append(item)

        log_cms_activity(
            request,
            action="upload",
            resource_type="gallery",
            resource_label=f"Bulk uploaded {len(created_items)} gallery photos",
            details={"count": len(created_items), "category": category},
        )
        return Response(
            AdminGalleryItemSerializer(
                created_items, many=True, context={"request": request}
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["post"])
    def reorder(self, request):
        items = request.data.get("items", [])
        if not isinstance(items, list):
            return Response({"error": "items list is required"}, status=400)
        with transaction.atomic():
            for entry in items:
                if "id" in entry and "display_order" in entry:
                    GalleryItem.objects.filter(id=entry["id"]).update(
                        display_order=int(entry["display_order"])
                    )
        return Response({"status": "reordered"})


class AdminEventViewSet(AdminCMSMixin, viewsets.ModelViewSet):
    queryset = Event.objects.all().order_by("display_order", "-start_date")
    serializer_class = EventSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["event_type", "status", "is_active", "is_featured"]
    search_fields = ["title", "summary", "location"]
    ordering_fields = ["display_order", "start_date", "created_at"]

    def perform_create(self, serializer):
        extra = {}
        if serializer.validated_data.get("status") == "published" and not serializer.validated_data.get("published_at"):
            extra["published_at"] = timezone.now()
        obj = serializer.save(**extra)
        log_cms_activity(
            self.request,
            action="create",
            resource_type="event",
            resource_id=str(obj.id),
            resource_label=obj.title,
        )

    def perform_update(self, serializer):
        extra = {}
        if serializer.validated_data.get("status") == "published" and not serializer.instance.published_at:
            extra["published_at"] = timezone.now()
        obj = serializer.save(**extra)
        log_cms_activity(
            self.request,
            action="update",
            resource_type="event",
            resource_id=str(obj.id),
            resource_label=obj.title,
        )

    def perform_destroy(self, instance):
        oid, label = str(instance.id), instance.title
        instance.delete()
        log_cms_activity(
            self.request,
            action="delete",
            resource_type="event",
            resource_id=oid,
            resource_label=label,
        )

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        event = self.get_object()
        event.status = "published"
        event.is_active = True
        event.published_at = event.published_at or timezone.now()
        event.save(update_fields=["status", "is_active", "published_at", "updated_at"])
        log_cms_activity(
            request,
            action="publish",
            resource_type="event",
            resource_id=str(event.id),
            resource_label=event.title,
        )
        return Response(EventSerializer(event, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        event = self.get_object()
        event.status = "archived"
        event.is_active = False
        event.save(update_fields=["status", "is_active", "updated_at"])
        log_cms_activity(
            request,
            action="update",
            resource_type="event",
            resource_id=str(event.id),
            resource_label=event.title,
            details={"status": "archived"},
        )
        return Response(EventSerializer(event, context={"request": request}).data)


class AdminNavigationViewSet(AdminCMSMixin, viewsets.ModelViewSet):
    queryset = NavigationItem.objects.all().order_by("location", "display_order", "label")
    serializer_class = NavigationItemSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ["location", "status", "is_active"]
    search_fields = ["label", "url"]

    def perform_create(self, serializer):
        obj = serializer.save()
        log_cms_activity(
            self.request,
            action="create",
            resource_type="navigation",
            resource_id=str(obj.id),
            resource_label=obj.label,
        )

    def perform_update(self, serializer):
        obj = serializer.save()
        log_cms_activity(
            self.request,
            action="update",
            resource_type="navigation",
            resource_id=str(obj.id),
            resource_label=obj.label,
        )

    def perform_destroy(self, instance):
        oid, label = str(instance.id), instance.label
        instance.delete()
        log_cms_activity(
            self.request,
            action="delete",
            resource_type="navigation",
            resource_id=oid,
            resource_label=label,
        )

    @action(detail=False, methods=["post"])
    def reorder(self, request):
        items = request.data.get("items", [])
        if not isinstance(items, list):
            return Response({"error": "items list is required"}, status=400)
        with transaction.atomic():
            for entry in items:
                if "id" in entry and "display_order" in entry:
                    NavigationItem.objects.filter(id=entry["id"]).update(
                        display_order=int(entry["display_order"])
                    )
        log_cms_activity(
            request,
            action="update",
            resource_type="navigation",
            resource_label="Reordered Navigation",
            details={"count": len(items)},
        )
        return Response({"status": "reordered"})


class AdminMediaAssetViewSet(AdminCMSMixin, viewsets.ModelViewSet):
    queryset = MediaAsset.objects.filter(is_active=True).order_by("-created_at")
    serializer_class = MediaAssetSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ["media_type", "folder"]
    search_fields = ["title", "alt_text", "caption", "folder"]

    def perform_create(self, serializer):
        uploaded = self.request.FILES.get("file")
        extra = {"uploaded_by": self.request.user, **_extract_media_metadata(uploaded)}
        obj = serializer.save(**extra)
        log_cms_activity(
            self.request,
            action="upload",
            resource_type="media",
            resource_id=str(obj.id),
            resource_label=obj.title,
            details={"folder": obj.folder, "size": obj.file_size},
        )

    def perform_update(self, serializer):
        uploaded = self.request.FILES.get("file")
        extra = _extract_media_metadata(uploaded) if uploaded else {}
        obj = serializer.save(**extra)
        log_cms_activity(
            self.request,
            action="update",
            resource_type="media",
            resource_id=str(obj.id),
            resource_label=obj.title,
            details={"replaced_file": bool(uploaded)},
        )

    @action(detail=False, methods=["post"], url_path="bulk-upload")
    def bulk_upload(self, request):
        files = request.FILES.getlist("files") or request.FILES.getlist("file")
        if not files:
            return Response(
                {"error": "Please select one or more files to upload."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        folder = (request.data.get("folder") or "general").strip()[:100]
        for f in files:
            temp_serializer = MediaAssetSerializer(data={"title": f.name, "file": f})
            temp_serializer.is_valid(raise_exception=True)

        created_assets = []
        with transaction.atomic():
            for f in files:
                title = os.path.splitext(f.name or "")[0].replace("_", " ").replace("-", " ").strip() or "Asset"
                extra = {"uploaded_by": request.user, **_extract_media_metadata(f)}
                asset = MediaAsset.objects.create(
                    title=title[:200],
                    file=f,
                    folder=folder,
                    **extra,
                )
                created_assets.append(asset)

        log_cms_activity(
            request,
            action="upload",
            resource_type="media",
            resource_label=f"Bulk uploaded {len(created_assets)} media files",
            details={"count": len(created_assets), "folder": folder},
        )
        return Response(
            MediaAssetSerializer(created_assets, many=True, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get"])
    def usage(self, request, pk=None):
        asset = self.get_object()
        refs = _find_media_references(asset)
        return Response({"asset_id": str(asset.id), "references": refs, "count": len(refs)})

    def destroy(self, request, *args, **kwargs):
        asset = self.get_object()
        force = str(request.query_params.get("force", "false")).lower() == "true"
        refs = _find_media_references(asset)
        if refs and not force:
            return Response(
                {
                    "error": (
                        f"'{asset.title}' is referenced by {len(refs)} item(s). "
                        "Remove those references first or confirm forced deletion."
                    ),
                    "references": refs,
                },
                status=status.HTTP_409_CONFLICT,
            )
        oid, label = str(asset.id), asset.title
        asset.delete()
        log_cms_activity(
            request,
            action="delete",
            resource_type="media",
            resource_id=oid,
            resource_label=label,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdminSiteSettingsView(AdminCMSMixin, APIView):
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def _get_settings(self):
        obj, _ = SiteSettings.objects.get_or_create(key="default")
        return obj

    def get(self, request):
        obj = self._get_settings()
        return Response(SiteSettingsSerializer(obj, context={"request": request}).data)

    def patch(self, request):
        obj = self._get_settings()
        serializer = SiteSettingsSerializer(
            obj, data=request.data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        updated = serializer.save(updated_by=request.user)
        log_cms_activity(
            request,
            action="settings_update",
            resource_type="site_settings",
            resource_id=str(updated.id),
            resource_label="Website Settings",
            details={"fields": list(request.data.keys())},
        )
        return Response(serializer.data)


class AdminSEOSettingsViewSet(AdminCMSMixin, viewsets.ModelViewSet):
    queryset = SEOSettings.objects.all().order_by("page_key")
    serializer_class = SEOSettingsSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filter_backends = [filters.SearchFilter]
    search_fields = ["page_key", "meta_title", "meta_description"]

    def perform_create(self, serializer):
        obj = serializer.save()
        log_cms_activity(
            self.request,
            action="settings_update",
            resource_type="seo",
            resource_id=str(obj.id),
            resource_label=obj.page_key,
        )

    def perform_update(self, serializer):
        obj = serializer.save()
        log_cms_activity(
            self.request,
            action="settings_update",
            resource_type="seo",
            resource_id=str(obj.id),
            resource_label=obj.page_key,
        )


class AdminActivityLogViewSet(AdminCMSMixin, viewsets.ReadOnlyModelViewSet):
    queryset = ActivityLog.objects.all().order_by("-created_at")
    serializer_class = ActivityLogSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ["action", "resource_type", "actor_username"]
    search_fields = ["actor_username", "resource_label", "resource_type"]

    def get_queryset(self):
        qs = super().get_queryset()
        date_from = self.request.query_params.get("date_from")
        date_to = self.request.query_params.get("date_to")
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
        return qs

    @action(detail=False, methods=["get"])
    def filters(self, request):
        actors = list(
            ActivityLog.objects.exclude(actor_username="")
            .values_list("actor_username", flat=True)
            .distinct()
            .order_by("actor_username")
        )
        resources = list(
            ActivityLog.objects.exclude(resource_type="")
            .values_list("resource_type", flat=True)
            .distinct()
            .order_by("resource_type")
        )
        actions = [c[0] for c in ActivityLog.ACTION_CHOICES]
        return Response({"actors": actors, "resources": resources, "actions": actions})
