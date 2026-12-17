from pathlib import Path
from django.conf import settings
from django.db import migrations
from django.utils import timezone


def _register_media_asset(MediaAsset, rel_path, title, folder, alt_text=""):
    """Create a MediaAsset record pointing to bundled cms_seed_media if not present."""
    seed_file = Path(settings.BASE_DIR) / "cms_seed_media" / rel_path
    file_size = seed_file.stat().st_size if seed_file.is_file() else 0
    width = None
    height = None
    if seed_file.is_file():
        try:
            from PIL import Image

            with Image.open(seed_file) as im:
                width, height = im.size
        except Exception:
            pass

    ext = Path(rel_path).suffix.lower()
    mime_type = "image/png" if ext == ".png" else "image/jpeg"

    MediaAsset.objects.get_or_create(
        file=rel_path,
        defaults={
            "title": title,
            "media_type": "image",
            "mime_type": mime_type,
            "file_size": file_size,
            "width": width,
            "height": height,
            "alt_text": alt_text or title,
            "caption": title,
            "folder": folder,
            "is_active": True,
        },
    )


def seed_website_content(apps, schema_editor):
    GalleryItem = apps.get_model("core", "GalleryItem")
    Program = apps.get_model("core", "Program")
    Achievement = apps.get_model("core", "Achievement")
    Faculty = apps.get_model("core", "Faculty")
    ContentPage = apps.get_model("core", "ContentPage")
    PageRevision = apps.get_model("core", "PageRevision")
    MediaAsset = apps.get_model("core", "MediaAsset")
    WhatsAppConfig = apps.get_model("core", "WhatsAppConfig")

    now = timezone.now()

    # 1. Seed all 12 public Gallery photos (All 12: Campus 3, Classroom 3, Events 3, Graduation 3)
    gallery_seed = [
        ("Campus Study Session", "campus", "gallery/IMG_0072.jpeg", "Students studying together on the Zainussunna Academy campus.", 1),
        ("Classroom Lectures", "classroom", "gallery/IMG_0097.jpeg", "Guided classroom instruction in classical Islamic sciences.", 2),
        ("Student Assembly", "events", "gallery/IMG_0113.jpeg", "Academy students gathered for an assembly session.", 3),
        ("Classical Library Study", "campus", "gallery/IMG_0122.jpeg", "Quiet study and research inside the academy library.", 4),
        ("Recreational Activities", "events", "gallery/IMG_0130.jpeg", "Students participating in structured co-curricular activities.", 5),
        ("Integrated Sharee'a Session", "classroom", "gallery/dars.jpg", "Students engaged in traditional Dars and Sharee'a study.", 6),
        ("Thahfeez Class", "classroom", "gallery/hifl.jpg", "Focused Qur'an memorization and Tajweed revision session.", 7),
        ("Academic Seminar", "events", "gallery/IMG_0190.jpeg", "Academic seminar and student discourse session.", 8),
        ("Graduation Convocation", "graduation", "gallery/gallery1.jpeg", "Convocation highlights celebrating graduating scholars.", 9),
        ("Traditional Certifications", "graduation", "gallery/gallery2.jpeg", "Presentation of traditional academic certifications.", 10),
        ("Convocation Ceremony", "graduation", "gallery/gallery3.jpeg", "Memorable moments from the annual convocation ceremony.", 11),
        ("Campus Library Hall", "campus", "gallery/gallery4.jpeg", "Inside the Zainussunna Academy study and library hall.", 12),
    ]
    for title, category, rel_path, caption, order in gallery_seed:
        item, created = GalleryItem.objects.get_or_create(
            title=title,
            defaults={
                "category": category,
                "image": rel_path,
                "caption": caption,
                "alt_text": title,
                "display_order": order,
                "is_visible": True,
                "is_featured": order <= 3,
                "status": "published",
            },
        )
        if not created and not item.image:
            item.image = rel_path
            item.save(update_fields=["image"])
        _register_media_asset(MediaAsset, rel_path, title, "gallery", title)

    # 2. Seed Programs matching website tracks
    programs_seed = [
        {
            "slug": "shareea",
            "name": "Integrated Sharee'a",
            "subtitle": "Da'wa Dars Program",
            "description": (
                "A comprehensive Islamic studies program centered on classical learning and "
                "guidance-oriented education. This track is designed for students seeking deep "
                "textual mastery alongside modern intellectual development."
            ),
            "image": "programs/dars.jpg",
            "min_age": 12,
            "max_age": 18,
            "display_order": 1,
            "config": {"duration": "4-6 Years", "qualification": "Aged 12-18"},
            "features": [
                {"icon": "book", "title": "Classical Study", "description": "In-depth study of core classical Islamic texts from primary sources."},
                {"icon": "structure", "title": "Structured Curriculum", "description": "Following traditional Mukhtasar methodology for conceptual clarity."},
                {"icon": "guidance", "title": "Guided Learning", "description": "Personal guidance under experienced Ustads with a focus on discipline."},
                {"icon": "community", "title": "Scholarly Environment", "description": "Fostering academic excellence within a righteous peer community."},
            ],
            "curriculum": [
                "Fiqh (Islamic Jurisprudence)",
                "Aqeedah (Islamic Creed)",
                "Seerah (Prophetic Biography)",
                "Hadith Studies",
                "Classical Arabic Grammar",
                "Usul al-Fiqh (Principles of Jurisprudence)",
                "Tafsir Foundations",
                "Logic & Rhetoric",
            ],
            "outcomes": [
                "Foundational knowledge of sacred sciences",
                "Ability to analyze classical texts",
                "Strong critical thinking skills",
                "Spiritual grounding and moral integrity",
                "Preparedness for higher scholarly pursuits",
            ],
            "faq": [
                {"q": "What is the core focus of the Integrated Sharee'a track?", "a": "The core focus is on primary classical texts (Mukhtasars) in Fiqh, Aqeedah, and Arabic Grammar."},
                {"q": "How does this program prepare students for modern challenges?", "a": "By combining traditional Dars methodology with modern research tools and contemporary textual analysis."},
                {"q": "Are there prerequisites for joining this track?", "a": "Candidates should have completed basic Islamic education and possess a sincere commitment to long-term study."},
            ],
        },
        {
            "slug": "thahfeez",
            "name": "Thahfīẓ-ul-Qu'an",
            "subtitle": "Thahfeel-ul-Qur'an Program",
            "description": (
                "A focused Hifz program dedicated to Qur'an memorization with precision, accuracy, "
                "and spiritual discipline. Our method emphasizes long-term retention and beautiful recitation."
            ),
            "image": "programs/hifl.jpg",
            "min_age": 9,
            "max_age": 15,
            "display_order": 2,
            "config": {"duration": "3-4 Years (Pace-based)", "qualification": "Aged 9-15"},
            "features": [
                {"icon": "memorization", "title": "Systematic Hifz", "description": "Personalized pacing adapted to each student's capacity."},
                {"icon": "tajweed", "title": "Tajweed Mastery", "description": "Strict emphasis on accurate pronunciation and rules of Tilawah."},
                {"icon": "revision", "title": "Daily Revision", "description": "Rigorous revision cycles (Muraja'ah) ensuring long-term retention."},
                {"icon": "discipline", "title": "Spiritual Focus", "description": "Fostering a deep, life-long connection with the Book of Allah."},
            ],
            "curriculum": [
                "Complete Qur'an Memorization",
                "Advanced Tajweed Rules",
                "Makharij & Sifat",
                "Etiquettes of the Qur'an",
                "Daily Muraja'ah Cycles",
                "Basic Qur'anic Vocabulary",
            ],
            "outcomes": [
                "Full memorization with high accuracy",
                "Mastery of Tajweed and recitation",
                "Disciplined routine and time management",
                "Strong character through Qur'anic values",
                "Ability to lead prayers (Imamah)",
            ],
            "faq": [
                {"q": "What makes your Hifz methodology unique?", "a": "We prioritize Itqan (precision) and Muraja'ah (retention) with structured daily revision cycles."},
                {"q": "How do you handle students with different memorization speeds?", "a": "Each student follows a personalized plan tailored to their individual capacity."},
            ],
        },
    ]
    for pdata in programs_seed:
        slug = pdata["slug"]
        prog, created = Program.objects.get_or_create(
            slug=slug,
            defaults={
                **pdata,
                "is_active": True,
                "status": "published",
            },
        )
        if not created and not prog.image:
            prog.image = pdata["image"]
            prog.save(update_fields=["image"])
        _register_media_asset(MediaAsset, pdata["image"], pdata["name"], "programs", pdata["name"])

    # 3. Seed Achievements matching public Achievements page
    achievements_seed = [
        ("First Rank in State Level Quran Recitation", "Our student secured the prestigious first rank in the state level Quran recitation competition held in Calicut.", "2024-03-15", "competition", "achievements/achievements1.jpeg", True, 1),
        ("100% Pass Rate in Classical Fiqh Board Exams", "Our graduating class achieved a perfect 100% pass rate in the final centralized board examinations for classical Fiqh studies.", "2024-02-20", "academic", "achievements/achievements2.jpeg", True, 2),
        ("5 New Huffaz Graduated This Term", "Five of our Thahfeel-ul-Qur'an students successfully completed their Qur'an memorization with strong retention.", "2024-01-10", "hifz", "achievements/achievements3.jpeg", False, 3),
        ("Excellence in Arabic Language & Grammar Contest", "Students representing Zainussunna Academy won top positions in the regional Arabic Grammar and translation symposium.", "2023-11-18", "competition", "achievements/achievements1.jpeg", False, 4),
        ("Traditional Dars Graduation (Sanad Ceremony)", "Graduation of our classical Sharee'a track students receiving their traditional teaching licenses (Sanads).", "2023-10-08", "academic", "achievements/achievements2.jpeg", False, 5),
        ("Successful Quran Retention Assessment", "All Thahfeez track students passed the strict retention assessment with high marks.", "2023-08-22", "hifz", "achievements/achievements3.jpeg", False, 6),
    ]
    for title, desc, date_str, cat, rel_path, featured, order in achievements_seed:
        ach, created = Achievement.objects.get_or_create(
            title=title,
            defaults={
                "description": desc,
                "date": date_str,
                "category": cat,
                "image": rel_path,
                "is_visible": True,
                "is_featured": featured,
                "status": "published",
                "display_order": order,
            },
        )
        if not created and not ach.image:
            ach.image = rel_path
            ach.save(update_fields=["image"])
    for idx, rel in enumerate(["achievements/achievements1.jpeg", "achievements/achievements2.jpeg", "achievements/achievements3.jpeg"], start=1):
        _register_media_asset(MediaAsset, rel, f"Achievement Photo {idx}", "achievements")

    # 4. Seed Faculty Roster with portraits
    faculty_seed = [
        ("Zubair Sa-adi Al-Arshadi", "Director - Zainussunna Academy", "M.A. Islamic Studies, Al-Azhar University", "A renowned scholar with over 20 years of experience in Islamic education dedicated to preserving classical scholarship.", "faculty/zubair.png", 1, True),
        ("Shihab Rahmani", "Asst. Instructor - Integrated Sharee'a", "Diploma in Islamic Theology", "Specializes in teaching Fiqh and Aqeedah with a focus on classical texts.", "faculty/shihab.png", 2, True),
        ("Hafiz Abdul Nasar Latheefi", "Lead Instructor - Qur'anic Studies", "Hifz-ul-Quran, Tajweed Certification", "An experienced Hafiz with expertise in Qur'an memorization and Tajweed mastery.", "faculty/nasar.png", 3, True),
        ("Saithalavi Saquafi", "Instructor - Integrated Sharee'a", "Fazil Saquafi", "Dedicated instructor mentoring students across classical Arabic and Islamic sciences.", "faculty/profile_default.png", 4, False),
        ("Haseeb Saquafi", "Instructor - Integrated Sharee'a", "Fazil Saquafi", "Specializes in foundational jurisprudence and student academic advising.", "faculty/profile_default.png", 5, False),
        ("Althaf Azhari", "Instructor - Integrated Sharee'a", "Al-Azhar Graduate", "Guides students in classical textual analysis and Arabic linguistics.", "faculty/profile_default.png", 6, False),
        ("Ramdash Saquafi", "Instructor - Integrated Sharee'a", "Fazil Saquafi", "Supports student discipline, curriculum pacing, and classical text revision.", "faculty/ramdash.png", 7, False),
        ("Shafeeq Azhari", "Instructor - Integrated Sharee'a", "Al-Azhar Graduate", "Focuses on Fiqh, Hadith methodology, and academic mentorship.", "faculty/shafeeq.png", 8, False),
    ]
    for name, role, qual, bio, rel_path, order, featured in faculty_seed:
        existing = Faculty.objects.filter(name=name).first()
        if not existing and name.startswith("Zubair"):
            existing = Faculty.objects.filter(name="Zabair Sa-adi Al-Arshadi").first()
        if existing is None:
            Faculty.objects.create(
                name=name,
                role=role,
                qualification=qual,
                bio=bio,
                photo=rel_path,
                display_order=order,
                status="active",
                is_visible=True,
                is_featured=featured,
                publish_status="published",
            )
        elif not existing.photo:
            existing.photo = rel_path
            existing.save(update_fields=["photo"])
        _register_media_asset(MediaAsset, rel_path, name, "faculty", name)

    # 5. Seed Core & Legal ContentPages
    pages_seed = [
        ("about", "About Zainussunna Academy", "Legacy of Authentic Islamic Scholarship", "Founded to preserve classical Islamic sciences with modern academic structure and personal mentorship.", 1),
        ("programs", "Our Programs", "Structured Academic Pathways", "Explore the Integrated Sharee'a and Thahfīẓ-ul-Qu'an tracks offered at Zainussunna Academy.", 2),
        ("contact", "Contact Us", "Connect With Zainussunna Academy", "Reach our administrative office for admissions, academic enquiries, and campus visits.", 3),
        ("privacy-policy", "Privacy Policy", "How We Protect Your Information", "At Zainussunna Academy, we safeguard all student, guardian, and applicant information responsibly.", 4),
        ("terms-conditions", "Terms & Conditions", "Academic & Portal Terms", "Guidelines governing admissions, student conduct, and use of Zainussunna Academy services.", 5),
        ("refund-policy", "Refund Policy", "Donation-Based Educational Policy", "Transparency regarding voluntary donations and institutional contributions.", 6),
        ("shipping-policy", "Shipping Policy", "Campus-Based Instruction", "Information regarding offline campus education and in-person certificate issuance.", 7),
    ]
    for slug, title, subtitle, intro, order in pages_seed:
        blocks = [{"type": "text", "order": 1, "data": {"content": f"<h2>{title}</h2><p>{intro}</p>"}}]
        page, created = ContentPage.objects.get_or_create(
            slug=slug,
            defaults={
                "title": title,
                "subtitle": subtitle,
                "introduction": intro,
                "is_published": True,
                "status": "published",
                "version": 1,
                "content_blocks": blocks,
                "published_at": now,
                "display_order": order,
                "is_system": True,
            },
        )
        if not PageRevision.objects.filter(page=page).exists():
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
                change_note="Initial public website seed",
                is_published_snapshot=True,
            )

    # 6. Seed default WhatsAppConfig if missing
    if not WhatsAppConfig.objects.exists():
        WhatsAppConfig.objects.create(
            phone_number="+919188441614",
            is_active=True,
            notify_on_submission=True,
            send_confirmation=True,
        )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0014_event_archived_status"),
    ]

    operations = [
        migrations.RunPython(seed_website_content, noop_reverse),
    ]
