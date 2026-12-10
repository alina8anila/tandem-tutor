from django.urls import include, path

from accounts.views import MeView
from tutor import views

app_name = "tutor"

urlpatterns = [
    path("health/", views.health, name="health"),
    path("me/", MeView.as_view(), name="me"),
    path("auth/", include("accounts.urls")),
    path("room/", views.RoomView.as_view(), name="room"),
    path("room/rotate-invite/", views.RotateInviteView.as_view(), name="rotate-invite"),
    path("onboarding/survey/", views.SurveyView.as_view(), name="survey"),
    path("calibration/start/", views.CalibrationStartView.as_view(), name="calibration-start"),
    path(
        "calibration/<uuid:session_id>/",
        views.CalibrationDetailView.as_view(),
        name="calibration-detail",
    ),
    path(
        "calibration/<uuid:session_id>/answer/",
        views.CalibrationAnswerView.as_view(),
        name="calibration-answer",
    ),
    path(
        "calibration/<uuid:session_id>/restart/",
        views.CalibrationRestartView.as_view(),
        name="calibration-restart",
    ),
]
