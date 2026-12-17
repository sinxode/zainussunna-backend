import json
from datetime import date, timedelta
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Program, ContentPage, Achievement, GalleryItem, Faculty, Admission
from .cms_models import (
    AdminUserProfile,
    LoginAttempt,
    PageSection,
    PageRevision,
    HomepageConfig,
    Event,
    NavigationItem,
    SiteSettings,
    SEOSettings,
    ActivityLog,
)


class CMSAuthenticationAndPermissionTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.superadmin = User.objects.create_superuser(
            username="cms_superadmin",
            email="superadmin@zainussunnaacademy.com",
            password="StrongPassword!2026",
        )
        self.regular_user = User.objects.create_user(
            username="faculty_only",
            email="faculty@zainussunnaacademy.com",
            password="FacultyPassword!2026",
        )
        self.editor_user = User.objects.create_user(
            username="cms_editor",
            email="editor@zainussunnaacademy.com",
            password="EditorPassword!2026",
        )
        AdminUserProfile.objects.create(
            user=self.editor_user,
            role="editor",
            display_name="Content Editor",
            is_active=True,
        )

    def _get_csrf(self):
        res = self.client.get("/api/core/cms/auth/csrf/")
        self.assertEqual(res.status_code, 200)
        return res.json()["csrfToken"]

    def test_unauthenticated_admin_endpoints_rejected(self):
        for url in [
            "/api/core/cms/auth/session/",
            "/api/core/cms/admin/overview/",
            "/api/core/cms/admin/pages/",
            "/api/core/cms/admin/homepage/",
            "/api/core/cms/admin/settings/",
            "/api/core/cms/admin/activity/",
        ]:
            res = self.client.get(url)
            self.assertIn(res.status_code, (401, 403), f"Expected auth failure on {url}")

    def test_non_admin_user_forbidden_on_cms_login(self):
        csrf = self._get_csrf()
        res = self.client.post(
            "/api/core/cms/auth/login/",
            data={"username": "faculty_only", "password": "FacultyPassword!2026"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(res.status_code, 403)
        session_res = self.client.get("/api/core/cms/auth/session/")
        self.assertIn(session_res.status_code, (401, 403))

    def test_superadmin_login_session_logout_and_password_change(self):
        csrf = self._get_csrf()
        login_res = self.client.post(
            "/api/core/cms/auth/login/",
            data={"username": "cms_superadmin", "password": "StrongPassword!2026"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(login_res.status_code, 200)
        self.assertTrue(login_res.json()["authenticated"])
        self.assertIn("sessionid", login_res.cookies)
        self.assertTrue(login_res.cookies["sessionid"]["httponly"])

        # Session check works
        session_res = self.client.get("/api/core/cms/auth/session/")
        self.assertEqual(session_res.status_code, 200)
        self.assertEqual(session_res.json()["user"]["role"], "super_admin")
        new_csrf = session_res.json()["csrfToken"]

        # Change password
        pw_res = self.client.post(
            "/api/core/cms/auth/change-password/",
            data={
                "current_password": "StrongPassword!2026",
                "new_password": "EvenStrongerPass!2027",
                "confirm_password": "EvenStrongerPass!2027",
            },
            format="json",
            HTTP_X_CSRFTOKEN=new_csrf,
        )
        self.assertEqual(pw_res.status_code, 200)
        self.superadmin.refresh_from_db()
        self.assertTrue(self.superadmin.check_password("EvenStrongerPass!2027"))

        # Activity log never contains raw passwords
        pw_log = ActivityLog.objects.filter(action="password_change").first()
        self.assertIsNotNone(pw_log)
        self.assertNotIn("EvenStrongerPass", json.dumps(pw_log.details))

        # Logout invalidates session
        csrf_after = self.client.get("/api/core/cms/auth/session/").json()["csrfToken"]
        logout_res = self.client.post(
            "/api/core/cms/auth/logout/",
            HTTP_X_CSRFTOKEN=csrf_after,
        )
        self.assertEqual(logout_res.status_code, 200)
        after_logout = self.client.get("/api/core/cms/auth/session/")
        self.assertIn(after_logout.status_code, (401, 403))

    def test_login_rate_limiting_and_temporary_lockout(self):
        csrf = self._get_csrf()
        for attempt_idx in range(4):
            res = self.client.post(
                "/api/core/cms/auth/login/",
                data={"username": "cms_superadmin", "password": "WrongPassword"},
                format="json",
                HTTP_X_CSRFTOKEN=csrf,
            )
            self.assertEqual(res.status_code, 401, f"Attempt {attempt_idx + 1}")

        # 5th failed attempt triggers temporary lockout (429)
        fifth = self.client.post(
            "/api/core/cms/auth/login/",
            data={"username": "cms_superadmin", "password": "WrongPassword"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(fifth.status_code, 429)

        # Even valid password is blocked while locked
        blocked = self.client.post(
            "/api/core/cms/auth/login/",
            data={"username": "cms_superadmin", "password": "StrongPassword!2026"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(blocked.status_code, 429)

    def test_extensible_editor_profile_can_access_admin_endpoints(self):
        csrf = self._get_csrf()
        res = self.client.post(
            "/api/core/cms/auth/login/",
            data={"username": "cms_editor", "password": "EditorPassword!2026"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["user"]["role"], "editor")
        overview = self.client.get("/api/core/cms/admin/overview/")
        self.assertEqual(overview.status_code, 200)


class CMSModelsPublishingAndPublicVisibilityTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin_tester",
            email="admin@zainussunnaacademy.com",
            password="AdminPassword!2026",
        )
        self.admin_client = APIClient()
        self.admin_client.force_authenticate(user=self.admin)
        self.public_client = APIClient()

    def test_model_validation_constraints(self):
        invalid_prog = Program(
            name="Bad Age",
            slug="bad-age",
            description="Test",
            min_age=20,
            max_age=10,
        )
        with self.assertRaises(ValidationError):
            invalid_prog.clean()

        invalid_event = Event(
            title="Bad Event",
            slug="bad-event",
            start_date=timezone.now(),
            end_date=timezone.now() - timedelta(hours=2),
        )
        with self.assertRaises(ValidationError):
            invalid_event.clean()

    def test_page_draft_separation_publish_revision_and_restore(self):
        # Create draft page via admin API
        create_res = self.admin_client.post(
            "/api/core/cms/admin/pages/",
            data={
                "title": "Campus Life",
                "slug": "campus-life",
                "subtitle": "Daily routine",
                "introduction": "Draft intro",
            },
            format="json",
        )
        self.assertEqual(create_res.status_code, 201)
        page_id = create_res.json()["id"]

        # Public API must NOT expose unpublished draft page
        pub_404 = self.public_client.get("/api/core/cms/public/pages/campus-life/")
        self.assertEqual(pub_404.status_code, 404)

        # Save draft sections
        sec_res = self.admin_client.put(
            f"/api/core/cms/admin/pages/{page_id}/sections/",
            data={
                "sections": [
                    {
                        "section_type": "rich_text",
                        "title": "Overview",
                        "content": {"html": "<p>Version 1 live body</p>"},
                        "display_order": 0,
                        "is_visible": True,
                    }
                ]
            },
            format="json",
        )
        self.assertEqual(sec_res.status_code, 200)

        # Publish v1
        pub_res = self.admin_client.post(
            f"/api/core/cms/admin/pages/{page_id}/publish/",
            data={"change_note": "Initial publish"},
            format="json",
        )
        self.assertEqual(pub_res.status_code, 200)
        rev1_id = pub_res.json()["revision"]["id"]

        # Public endpoint now serves v1
        live_v1 = self.public_client.get("/api/core/cms/public/pages/campus-life/")
        self.assertEqual(live_v1.status_code, 200)
        self.assertEqual(live_v1.json()["title"], "Campus Life")
        self.assertEqual(len(live_v1.json()["sections"]), 1)

        # Edit draft without publishing -> live public version MUST remain "Campus Life"
        self.admin_client.patch(
            f"/api/core/cms/admin/pages/{page_id}/",
            data={"title": "Campus Life (Draft Edit)"},
            format="json",
        )
        live_still_v1 = self.public_client.get("/api/core/cms/public/pages/campus-life/")
        self.assertEqual(live_still_v1.json()["title"], "Campus Life")

        # Publish v2
        self.admin_client.post(
            f"/api/core/cms/admin/pages/{page_id}/publish/",
            data={"change_note": "Updated title"},
            format="json",
        )
        live_v2 = self.public_client.get("/api/core/cms/public/pages/campus-life/")
        self.assertEqual(live_v2.json()["title"], "Campus Life (Draft Edit)")

        # Restore v1 and publish immediately
        restore_res = self.admin_client.post(
            f"/api/core/cms/admin/pages/{page_id}/restore-revision/",
            data={"revision_id": rev1_id, "publish_immediately": True},
            format="json",
        )
        self.assertEqual(restore_res.status_code, 200)
        live_restored = self.public_client.get("/api/core/cms/public/pages/campus-life/")
        self.assertEqual(live_restored.json()["title"], "Campus Life")
        self.assertTrue(ActivityLog.objects.filter(action="restore", resource_type="page").exists())

    def test_homepage_draft_vs_published_isolation(self):
        # Update draft only
        patch_res = self.admin_client.patch(
            "/api/core/cms/admin/homepage/",
            data={
                "draft_data": {
                    **HomepageConfig.default_payload(),
                    "hero": {
                        **HomepageConfig.default_payload()["hero"],
                        "overline": "Draft Overline Only",
                    },
                }
            },
            format="json",
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertTrue(patch_res.json()["has_unpublished_changes"])

        # Public homepage must still serve published overline
        pub_before = self.public_client.get("/api/core/cms/public/homepage/")
        self.assertEqual(pub_before.status_code, 200)
        self.assertNotEqual(
            pub_before.json()["data"]["hero"]["overline"], "Draft Overline Only"
        )

        # Publish homepage
        pub_action = self.admin_client.post("/api/core/cms/admin/homepage/publish/")
        self.assertEqual(pub_action.status_code, 200)

        pub_after = self.public_client.get("/api/core/cms/public/homepage/")
        self.assertEqual(pub_after.json()["data"]["hero"]["overline"], "Draft Overline Only")

    def test_draft_events_and_achievements_hidden_from_public(self):
        Event.objects.create(
            title="Secret Draft Event",
            slug="secret-draft-event",
            start_date=timezone.now() + timedelta(days=5),
            status="draft",
            is_active=True,
        )
        Event.objects.create(
            title="Public Annual Conference",
            slug="public-annual-conference",
            start_date=timezone.now() + timedelta(days=10),
            status="published",
            is_active=True,
        )
        events_res = self.public_client.get("/api/core/cms/public/events/")
        titles = [e["title"] for e in events_res.json().get("results", events_res.json())]
        self.assertIn("Public Annual Conference", titles)
        self.assertNotIn("Secret Draft Event", titles)

        Achievement.objects.create(
            title="Draft Award",
            description="Pending",
            date=date.today(),
            status="draft",
            is_visible=True,
        )
        ach_res = self.public_client.get("/api/core/achievements/")
        ach_titles = [a["title"] for a in ach_res.json().get("results", ach_res.json())]
        self.assertNotIn("Draft Award", ach_titles)

    def test_program_delete_protection_returns_conflict_when_admissions_exist(self):
        prog = Program.objects.create(
            name="Protected Program",
            slug="protected-program",
            description="Desc",
            min_age=10,
            max_age=18,
            is_active=True,
        )
        Admission.objects.create(
            program=prog,
            name="Applicant One",
            dob=date(2012, 1, 1),
            phone="9876543210",
            email="applicant@gmail.com",
            address_house_name="House",
            address_place="Place",
            address_post_office="PO",
            address_pin_code="679562",
            address_state="Kerala",
            address_district="Thrissur",
        )
        del_res = self.admin_client.delete(f"/api/core/cms/admin/programs/{prog.id}/")
        self.assertEqual(del_res.status_code, 409)

    def test_existing_public_content_slug_lookup_preserved(self):
        ContentPage.objects.get_or_create(
            slug="privacy-policy",
            defaults={
                "title": "Privacy Policy",
                "is_published": True,
                "status": "published",
            },
        )
        res = self.public_client.get("/api/core/content/privacy-policy/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["slug"], "privacy-policy")

    def test_seeded_gallery_and_media_fallback_serve(self):
        pub_res = self.public_client.get("/api/core/gallery/")
        self.assertEqual(pub_res.status_code, 200)
        payload = pub_res.json()
        results = payload.get("results", payload)
        self.assertGreaterEqual(len(results), 12)
        media_res = self.public_client.get("/media/gallery/IMG_0072.jpeg")
        self.assertEqual(media_res.status_code, 200)


class CMSModulesCRUDAndValidationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="module_admin",
            email="modadmin@zainussunnaacademy.com",
            password="ModAdminPassword!2026",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)
        self.public_client = APIClient()

    def _make_png_file(self, name="sample.png"):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile

        buf = io.BytesIO()
        Image.new("RGB", (20, 20), color=(245, 241, 234)).save(buf, format="PNG")
        return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")

    def test_programs_crud_search_and_reorder(self):
        create_res = self.client.post(
            "/api/core/cms/admin/programs/",
            data={
                "name": "Diploma in Arabic",
                "slug": "diploma-arabic",
                "subtitle": "Foundational Track",
                "short_description": "Intensive Arabic studies",
                "description": "Full curriculum description",
                "min_age": 12,
                "max_age": 22,
                "duration": "2 Years",
                "eligibility": "Completed 7th grade",
                "curriculum": ["Nahw", "Sarf"],
                "faq": [{"q": "Duration?", "a": "2 Years"}],
                "status": "published",
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(create_res.status_code, 201)
        prog_id = create_res.json()["id"]

        search_res = self.client.get("/api/core/cms/admin/programs/?search=Arabic")
        self.assertEqual(search_res.status_code, 200)
        self.assertEqual(len(search_res.json()["results"]), 1)

        reorder_res = self.client.post(
            "/api/core/cms/admin/programs/reorder/",
            data={"items": [{"id": prog_id, "display_order": 5}]},
            format="json",
        )
        self.assertEqual(reorder_res.status_code, 200)
        self.assertEqual(Program.objects.get(id=prog_id).display_order, 5)

    def test_faculty_and_achievements_crud(self):
        fac_res = self.client.post(
            "/api/core/cms/admin/faculty/",
            data={
                "name": "Ustadh Kareem",
                "role": "Senior Lecturer",
                "qualification": "Alim, Fazil",
                "bio": "10 years teaching Fiqh.",
                "status": "active",
                "is_visible": True,
                "publish_status": "published",
            },
            format="json",
        )
        self.assertEqual(fac_res.status_code, 201)

        ach_res = self.client.post(
            "/api/core/cms/admin/achievements/",
            data={
                "title": "State Debate Winners",
                "description": "First prize in classical debate.",
                "date": "2026-01-15",
                "category": "competition",
                "is_featured": True,
                "is_visible": True,
                "status": "published",
            },
            format="json",
        )
        self.assertEqual(ach_res.status_code, 201)

    def test_gallery_bulk_upload_and_server_validation(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        bad_file = SimpleUploadedFile("script.exe", b"MZ...", content_type="application/octet-stream")
        bad_res = self.client.post(
            "/api/core/cms/admin/gallery/bulk-upload/",
            data={"images": [bad_file], "category": "campus"},
            format="multipart",
        )
        self.assertEqual(bad_res.status_code, 400)

        f1 = self._make_png_file("campus1.png")
        f2 = self._make_png_file("campus2.png")
        ok_res = self.client.post(
            "/api/core/cms/admin/gallery/bulk-upload/",
            data={"images": [f1, f2], "category": "campus", "status": "published"},
            format="multipart",
        )
        self.assertEqual(ok_res.status_code, 201)
        self.assertEqual(len(ok_res.json()), 2)

    def test_events_publish_and_archive(self):
        ev_res = self.client.post(
            "/api/core/cms/admin/events/",
            data={
                "title": "Annual Convocation",
                "slug": "annual-convocation",
                "event_type": "event",
                "summary": "Celebrating graduates",
                "start_date": timezone.now().isoformat(),
                "status": "draft",
            },
            format="json",
        )
        self.assertEqual(ev_res.status_code, 201)
        ev_id = ev_res.json()["id"]

        pub_res = self.client.post(f"/api/core/cms/admin/events/{ev_id}/publish/")
        self.assertEqual(pub_res.status_code, 200)
        self.assertEqual(pub_res.json()["status"], "published")

        arch_res = self.client.post(f"/api/core/cms/admin/events/{ev_id}/archive/")
        self.assertEqual(arch_res.status_code, 200)
        self.assertEqual(arch_res.json()["status"], "archived")

    def test_navigation_validation_and_reorder(self):
        bad_url = self.client.post(
            "/api/core/cms/admin/navigation/",
            data={"location": "header", "label": "XSS", "url": "javascript:alert(1)"},
            format="json",
        )
        self.assertEqual(bad_url.status_code, 400)

        parent_res = self.client.post(
            "/api/core/cms/admin/navigation/",
            data={"location": "header", "label": "Academics", "url": "/programs", "display_order": 1},
            format="json",
        )
        self.assertEqual(parent_res.status_code, 201)
        pid = parent_res.json()["id"]

        self_parent = self.client.patch(
            f"/api/core/cms/admin/navigation/{pid}/",
            data={"parent": pid},
            format="json",
        )
        self.assertEqual(self_parent.status_code, 400)

    def test_media_library_upload_usage_and_safe_delete(self):
        img = self._make_png_file("hero_test.png")
        upload_res = self.client.post(
            "/api/core/cms/admin/media/",
            data={"title": "Hero Test", "file": img, "folder": "homepage", "alt_text": "Campus"},
            format="multipart",
        )
        self.assertEqual(upload_res.status_code, 201)
        asset_id = upload_res.json()["id"]
        asset_url = upload_res.json()["url"]

        # Reference asset in HomepageConfig draft_data
        hp, _ = HomepageConfig.objects.update_or_create(
            key="default",
            defaults={
                "draft_data": {"hero": {"image": asset_url}},
                "published_data": {},
            },
        )
        usage_res = self.client.get(f"/api/core/cms/admin/media/{asset_id}/usage/")
        self.assertEqual(usage_res.status_code, 200)
        self.assertEqual(usage_res.json()["count"], 1)

        # Safe delete blocks with 409 unless forced
        del_blocked = self.client.delete(f"/api/core/cms/admin/media/{asset_id}/")
        self.assertEqual(del_blocked.status_code, 409)

        hp.draft_data = {}
        hp.save()
        del_ok = self.client.delete(f"/api/core/cms/admin/media/{asset_id}/")
        self.assertEqual(del_ok.status_code, 204)

    def test_seo_settings_sitemap_site_settings_and_activity_filters(self):
        seo_res = self.client.post(
            "/api/core/cms/admin/seo/",
            data={
                "page_key": "programs",
                "meta_title": "Academic Programs | Zainussunna Academy",
                "meta_description": "Explore Integrated Shareea and Quranic Studies.",
            },
            format="json",
        )
        self.assertEqual(seo_res.status_code, 201)

        settings_res = self.client.patch(
            "/api/core/cms/admin/settings/",
            data={"site_name": "Zainussunna Academy", "contact_phone": "+91 90376 01403"},
            format="json",
        )
        self.assertEqual(settings_res.status_code, 200)

        sitemap_res = self.public_client.get("/api/core/cms/public/sitemap/")
        self.assertEqual(sitemap_res.status_code, 200)
        self.assertGreaterEqual(sitemap_res.json()["count"], 1)

        today_str = timezone.now().date().isoformat()
        act_res = self.client.get(f"/api/core/cms/admin/activity/?action=settings_update&date_from={today_str}")
        self.assertEqual(act_res.status_code, 200)
        self.assertGreaterEqual(len(act_res.json()["results"]), 1)

        filters_res = self.client.get("/api/core/cms/admin/activity/filters/")
        self.assertEqual(filters_res.status_code, 200)
        self.assertIn("settings_update", filters_res.json()["actions"])

    def test_preview_token_authorization_draft_resolution_and_expiry(self):
        from unittest.mock import patch

        # Unauthenticated cannot mint preview token
        unauth = self.public_client.post(
            "/api/core/cms/admin/preview-token/",
            data={"resource_type": "homepage"},
            format="json",
        )
        self.assertIn(unauth.status_code, (401, 403))

        # Invalid token rejected
        bad_resolve = self.public_client.get("/api/core/cms/public/preview/?token=invalid:token")
        self.assertEqual(bad_resolve.status_code, 403)

        # Save draft homepage without publishing
        self.client.patch(
            "/api/core/cms/admin/homepage/",
            data={
                "draft_data": {
                    **HomepageConfig.default_payload(),
                    "hero": {
                        **HomepageConfig.default_payload()["hero"],
                        "overline": "Preview Only Overline",
                    },
                }
            },
            format="json",
        )

        mint = self.client.post(
            "/api/core/cms/admin/preview-token/",
            data={"resource_type": "homepage"},
            format="json",
        )
        self.assertEqual(mint.status_code, 200)
        token = mint.json()["token"]

        # Valid token resolves draft content
        resolved = self.public_client.get(f"/api/core/cms/public/preview/?token={token}")
        self.assertEqual(resolved.status_code, 200)
        self.assertTrue(resolved.json()["is_preview"])
        self.assertEqual(resolved.json()["data"]["hero"]["overline"], "Preview Only Overline")

        # Expired token rejected
        with patch("core.cms_views.PREVIEW_TOKEN_MAX_AGE_SECONDS", -1):
            expired = self.public_client.get(f"/api/core/cms/public/preview/?token={token}")
            self.assertEqual(expired.status_code, 403)

    def test_admissions_and_enquiries_regression_preserved(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        prog = Program.objects.create(
            name="Integrated Shareea Reg",
            slug="shareea-reg",
            description="Test",
            min_age=10,
            max_age=20,
            is_active=True,
            status="published",
        )

        # Public enquiry creation works
        enq_res = self.public_client.post(
            "/api/core/enquiries/",
            data={
                "name": "Test Parent",
                "email": "parent@gmail.com",
                "phone": "+919876543210",
                "program_interest": str(prog.id),
                "tagged_programs": [prog.slug],
                "message": "Interested in admission",
            },
            format="json",
        )
        self.assertEqual(enq_res.status_code, 201)

        # Public admission multi-step flow works
        photo = self._make_png_file("student.png")
        adm_res = self.public_client.post(
            "/api/core/admissions/",
            data={
                "program": str(prog.id),
                "step": 1,
                "time_spent": 10,
                "student_photo": photo,
                "step_data": json.dumps({
                    "name": "Student Test",
                    "dob": "2012-05-10",
                    "phone": "9876543210",
                    "email": "student@gmail.com",
                    "address_house_name": "Bait",
                    "address_place": "Vadakkekkad",
                    "address_post_office": "Vadakkekkad",
                    "address_pin_code": "679562",
                    "address_state": "Kerala",
                    "address_district": "Thrissur",
                }),
            },
            format="multipart",
        )
        self.assertEqual(adm_res.status_code, 201)
        adm_id = adm_res.json()["id"]

        step2_res = self.public_client.post(
            f"/api/core/admissions/{adm_id}/complete_step/",
            data={
                "step_data": {
                    "madrassa_name": "Noorul Islam",
                    "class_stopped": "7",
                    "school_college": "Govt HS",
                    "standard": "8",
                    "languages_known": ["Arabic", "English"],
                },
                "time_spent": 12,
            },
            format="json",
        )
        self.assertEqual(step2_res.status_code, 200)

        step3_res = self.public_client.post(
            f"/api/core/admissions/{adm_id}/complete_step/",
            data={
                "step_data": {
                    "guardian_name": "Parent Name",
                    "guardian_relation": "Father",
                    "guardian_phone": "9876543210",
                    "guardian_email": "parent@gmail.com",
                    "guardian_occupation": "Teacher",
                },
                "time_spent": 8,
            },
            format="json",
        )
        self.assertEqual(step3_res.status_code, 200)

        sub_res = self.public_client.post(f"/api/core/admissions/{adm_id}/submit/")
        self.assertEqual(sub_res.status_code, 200)
        self.assertEqual(sub_res.json()["state"], "submitted")

    def test_media_replacement_invalid_type_and_seo_validation(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        # Bad media type rejected
        bad = SimpleUploadedFile("malware.js", b"alert(1)", content_type="application/javascript")
        bad_res = self.client.post(
            "/api/core/cms/admin/media/",
            data={"title": "Bad", "file": bad},
            format="multipart",
        )
        self.assertEqual(bad_res.status_code, 400)

        # Valid upload + replacement updates metadata
        f1 = self._make_png_file("orig.png")
        up = self.client.post(
            "/api/core/cms/admin/media/",
            data={"title": "Original", "file": f1, "folder": "general"},
            format="multipart",
        )
        self.assertEqual(up.status_code, 201)
        mid = up.json()["id"]

        f2 = self._make_png_file("replaced.png")
        rep = self.client.patch(
            f"/api/core/cms/admin/media/{mid}/",
            data={"title": "Replaced", "file": f2},
            format="multipart",
        )
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(rep.json()["title"], "Replaced")

        # SEO length validation rejects >200 char meta title
        seo_bad = self.client.post(
            "/api/core/cms/admin/seo/",
            data={"page_key": "too-long", "meta_title": "X" * 205},
            format="json",
        )
        self.assertEqual(seo_bad.status_code, 400)
