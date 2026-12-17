"""
URL Configuration for Backend
"""
import os
from django.contrib import admin
from core.admin import admin_site
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.http import Http404, JsonResponse
from django.utils._os import safe_join
from django.views.static import serve
from rest_framework.decorators import api_view
from rest_framework.response import Response


def serve_media(request, path):
    """Serve uploaded media from MEDIA_ROOT, falling back to bundled cms_seed_media."""
    try:
        full_media = safe_join(str(settings.MEDIA_ROOT), path)
    except ValueError as exc:
        raise Http404("Invalid media path") from exc
    if os.path.isfile(full_media):
        return serve(request, path, document_root=settings.MEDIA_ROOT)
    seed_root = settings.BASE_DIR / "cms_seed_media"
    return serve(request, path, document_root=seed_root)


def health_check(request):
    """Simple health check for Render deployment"""
    return JsonResponse({"status": "ok"})


@api_view(['GET'])
def api_root(request):
    """API root - list available endpoints"""
    return Response({
        'message': 'Zainussunna Academy API',
        'version': '1.0.0',
        'endpoints': {
            'programs': '/api/programs/',
            'admissions': '/api/admissions/',
            'content': '/api/content/',
            'achievements': '/api/achievements/',
            'gallery': '/api/gallery/',
            'enquiries': '/api/enquiries/',
            'analytics': '/api/analytics/',
            'auth': '/api/auth/',
            'health': '/api/health/',
        },
        'documentation': '/api/docs/',
    })


urlpatterns = [
    path('admin/', admin.site.urls),
    path('zainussunna-admin/', admin_site.urls),
    path('api/', api_root),
    path('api/core/', include('core.urls')),
    path('health/', health_check),
]

# Serve media files in development AND production (MEDIA_ROOT + cms_seed_media fallback)
urlpatterns += [
    re_path(r'^media/(?P<path>.*)$', serve_media),
    re_path(r'^static/(?P<path>.*)$', serve, {'document_root': settings.STATIC_ROOT}),
]

