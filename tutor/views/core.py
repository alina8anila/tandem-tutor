import json
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.http import FileResponse
from django.templatetags.static import static
from django.views.generic import TemplateView
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

STATIC_DIR = Path(settings.BASE_DIR) / "static"

FRONTEND_RELEASE = "20261220-profile"
FRONTEND_MODULES = (
    "api.js",
    "clipboard.js",
    "labels.js",
    "lesson-copy.js",
    "ui-copy.js",
    "screens/auth.js",
    "screens/calibration.js",
    "screens/home.js",
    "screens/lesson.js",
    "screens/lesson-help.js",
    "screens/profile.js",
    "screens/result.js",
    "screens/survey.js",
    "screens/topic-requests.js",
    "screens/vocabulary.js",
)


class AppView(TemplateView):
    template_name = "index.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        imports = {}
        for module in FRONTEND_MODULES:
            path = f"js/{module}"
            imports[f"{settings.STATIC_URL}{path}"] = f"{static(path)}?v={FRONTEND_RELEASE}"
        context["module_import_map"] = json.dumps({"imports": imports})
        context["frontend_release"] = FRONTEND_RELEASE
        return context


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    """Health-check для Render і локальної перевірки каркаса."""
    db_ok = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:  # noqa: BLE001 - health не має падати
        db_ok = False

    ai_mode = "mock" if settings.AI_MOCK or not settings.AI_ENABLED else "real"
    payload = {
        "status": "ok" if db_ok else "degraded",
        "db": "ok" if db_ok else "error",
        "ai_mode": ai_mode,
    }
    code = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    return Response(payload, status=code)


def _static_file(filename: str, content_type: str):
    path = STATIC_DIR / filename
    return FileResponse(open(path, "rb"), content_type=content_type)


def service_worker(request):
    response = _static_file("sw.js", "application/javascript")
    response["Cache-Control"] = "no-cache"
    return response


def manifest(request):
    return _static_file("manifest.webmanifest", "application/manifest+json")


def offline(request):
    return _static_file("offline.html", "text/html; charset=utf-8")
