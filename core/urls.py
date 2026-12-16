"""
URL Configuration for Academic Admission System
"""
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .views import (
    # Faculty Dashboard Views
    FacultyLoginView, FacultyProfileView, FacultyDashboardView,
    FacultyClassesView, FacultyActivityView, FacultyClassStudentsView,
    FacultyClassAttendanceView, FacultyStudentDetailView, FacultyStudentAttendanceView,
    FacultyStudentNotesView, SaveAttendanceView,
    # Original views
    attendance_list, attendance_detail, faculty_list, class_list, class_detail,
    student_list, student_detail,
    # Public API ViewSets
    ProgramViewSet, AchievementViewSet, GalleryViewSet, FacultyViewSet,
    ContentPageViewSet, EnquiryViewSet, HealthCheckView,
    AdmissionViewSet, WhatsAppConfigViewSet
)
from .cms_auth import (
    CMSCsrfView,
    CMSLoginView,
    CMSLogoutView,
    CMSSessionView,
    CMSChangePasswordView,
)
from .cms_views import (
    PublicHomepageView,
    PublicPageViewSet,
    PublicEventViewSet,
    PublicNavigationView,
    PublicSiteSettingsView,
    PublicSEOView,
    PublicSitemapView,
    PublicPreviewResolveView,
    AdminOverviewView,
    AdminPreviewTokenView,
    AdminHomepageView,
    AdminHomepagePublishView,
    AdminHomepageDiscardView,
    AdminPageViewSet,
    AdminProgramViewSet,
    AdminFacultyViewSet,
    AdminAchievementViewSet,
    AdminGalleryViewSet,
    AdminEventViewSet,
    AdminNavigationViewSet,
    AdminMediaAssetViewSet,
    AdminSiteSettingsView,
    AdminSEOSettingsViewSet,
    AdminActivityLogViewSet,
)

router = DefaultRouter()
# Register public API endpoints
router.register(r'programs', ProgramViewSet, basename='program')
router.register(r'achievements', AchievementViewSet, basename='achievement')
router.register(r'gallery', GalleryViewSet, basename='gallery')
router.register(r'faculty', FacultyViewSet, basename='faculty')
router.register(r'content', ContentPageViewSet, basename='content')
router.register(r'admissions', AdmissionViewSet, basename='admission')
router.register(r'whatsapp', WhatsAppConfigViewSet, basename='whatsapp')

# CMS Public Router
cms_public_router = DefaultRouter()
cms_public_router.register(r'pages', PublicPageViewSet, basename='cms-public-page')
cms_public_router.register(r'events', PublicEventViewSet, basename='cms-public-event')

# CMS Protected Admin Router
cms_admin_router = DefaultRouter()
cms_admin_router.register(r'pages', AdminPageViewSet, basename='cms-admin-page')
cms_admin_router.register(r'programs', AdminProgramViewSet, basename='cms-admin-program')
cms_admin_router.register(r'faculty', AdminFacultyViewSet, basename='cms-admin-faculty')
cms_admin_router.register(r'achievements', AdminAchievementViewSet, basename='cms-admin-achievement')
cms_admin_router.register(r'gallery', AdminGalleryViewSet, basename='cms-admin-gallery')
cms_admin_router.register(r'events', AdminEventViewSet, basename='cms-admin-event')
cms_admin_router.register(r'navigation', AdminNavigationViewSet, basename='cms-admin-navigation')
cms_admin_router.register(r'media', AdminMediaAssetViewSet, basename='cms-admin-media')
cms_admin_router.register(r'seo', AdminSEOSettingsViewSet, basename='cms-admin-seo')
cms_admin_router.register(r'activity', AdminActivityLogViewSet, basename='cms-admin-activity')

urlpatterns = [
    # JWT Authentication
    path('auth/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    
    # Faculty Dashboard API
    path('faculty/login/', FacultyLoginView.as_view(), name='faculty_login'),
    path('faculty/profile/', FacultyProfileView.as_view(), name='faculty_profile'),
    path('faculty/dashboard/', FacultyDashboardView.as_view(), name='faculty_dashboard'),
    path('faculty/classes/', FacultyClassesView.as_view(), name='faculty_classes'),
    path('faculty/classes/<str:class_id>/students/', FacultyClassStudentsView.as_view(), name='faculty_class_students'),
    path('faculty/classes/<str:class_id>/attendance/', FacultyClassAttendanceView.as_view(), name='faculty_class_attendance'),
    path('faculty/activity/', FacultyActivityView.as_view(), name='faculty_activity'),
    path('faculty/students/<str:student_id>/', FacultyStudentDetailView.as_view(), name='faculty_student_detail'),
    path('faculty/students/<str:student_id>/attendance/', FacultyStudentAttendanceView.as_view(), name='faculty_student_attendance'),
    path('faculty/students/<str:student_id>/notes/', FacultyStudentNotesView.as_view(), name='faculty_add_note'),
    path('faculty/classes/<str:class_id>/save-attendance/', SaveAttendanceView.as_view(), name='faculty_save_attendance'),
    
    # Additional endpoints
    path('faculties/', faculty_list, name='faculty_list'),
    path('classes/', class_list, name='class_list'),
    path('classes/<str:pk>/', class_detail, name='class_detail'),
    path('attendances/', attendance_list, name='attendance_list'),
    path('attendances/<str:pk>/', attendance_detail, name='attendance_detail'),
    path('student-list/', student_list, name='student_list'),
    path('students/<str:pk>/', student_detail, name='student_detail'),
    
    # Router URLs (ViewSets)
    path('', include(router.urls)),

    # CMS Authentication (HTTP-only Session + CSRF)
    path('cms/auth/csrf/', CMSCsrfView.as_view(), name='cms_csrf'),
    path('cms/auth/login/', CMSLoginView.as_view(), name='cms_login'),
    path('cms/auth/logout/', CMSLogoutView.as_view(), name='cms_logout'),
    path('cms/auth/session/', CMSSessionView.as_view(), name='cms_session'),
    path('cms/auth/change-password/', CMSChangePasswordView.as_view(), name='cms_change_password'),

    # CMS Public Endpoints (published only)
    path('cms/public/homepage/', PublicHomepageView.as_view(), name='cms_public_homepage'),
    path('cms/public/navigation/', PublicNavigationView.as_view(), name='cms_public_navigation'),
    path('cms/public/settings/', PublicSiteSettingsView.as_view(), name='cms_public_settings'),
    path('cms/public/seo/', PublicSEOView.as_view(), name='cms_public_seo'),
    path('cms/public/sitemap/', PublicSitemapView.as_view(), name='cms_public_sitemap'),
    path('cms/public/preview/', PublicPreviewResolveView.as_view(), name='cms_public_preview'),
    path('cms/public/', include(cms_public_router.urls)),

    # CMS Protected Admin Endpoints
    path('cms/admin/overview/', AdminOverviewView.as_view(), name='cms_admin_overview'),
    path('cms/admin/preview-token/', AdminPreviewTokenView.as_view(), name='cms_admin_preview_token'),
    path('cms/admin/homepage/', AdminHomepageView.as_view(), name='cms_admin_homepage'),
    path('cms/admin/homepage/publish/', AdminHomepagePublishView.as_view(), name='cms_admin_homepage_publish'),
    path('cms/admin/homepage/discard/', AdminHomepageDiscardView.as_view(), name='cms_admin_homepage_discard'),
    path('cms/admin/settings/', AdminSiteSettingsView.as_view(), name='cms_admin_settings'),
    path('cms/admin/', include(cms_admin_router.urls)),

    # Public endpoints
    path('enquiries/', EnquiryViewSet.as_view({'post': 'create'}), name='enquiry-create'),
    path('health/', HealthCheckView.as_view(), name='health-check'),
]
