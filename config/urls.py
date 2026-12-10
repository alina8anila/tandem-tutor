import re

from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path

from tutor import views as tutor_views
from tutor.views.core import AppView

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("api/v1/", include("tutor.urls")),
    # PWA-файли мають жити в корені, щоб service worker отримав scope "/".
    path("sw.js", tutor_views.service_worker, name="service-worker"),
    path("manifest.webmanifest", tutor_views.manifest, name="manifest"),
    path("offline.html", tutor_views.offline, name="offline"),
]

# SPA catch-all: усе, крім API, статики й адмінки, віддає index.html.
_excluded = rf"api/|static/|media/|{re.escape(settings.ADMIN_URL)}"
urlpatterns += [
    re_path(
        rf"^(?!{_excluded}).*$",
        AppView.as_view(),
        name="spa",
    ),
]
