from django.urls import include, path

from accounts.views import MeView
from tutor import views
from tutor.views.vocabulary import VocabularyDetailView, VocabularyDueView, VocabularyReviewView, VocabularyView
from tutor.views.lessons import (
    LessonHistoryView, LessonMissionConfirmView, LessonReadyView, LessonReplayView,
    LessonRequestDetailView, LessonRequestView,
)

app_name = "tutor"

urlpatterns = [
    path("vocabulary/", VocabularyView.as_view(), name="vocabulary"),
    path("vocabulary/due/", VocabularyDueView.as_view(), name="vocabulary-due"),
    path("vocabulary/<int:word_id>/", VocabularyDetailView.as_view(), name="vocabulary-detail"),
    path("vocabulary/<int:word_id>/review/", VocabularyReviewView.as_view(), name="vocabulary-review"),
    path("lesson-requests/", LessonRequestView.as_view(), name="lesson-requests"),
    path("lesson-requests/<int:request_id>/", LessonRequestDetailView.as_view(), name="lesson-request"),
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
    path(
        "lessons/generate/",
        views.LessonGenerateView.as_view(),
        name="lesson-generate",
    ),
    path(
        "lessons/current/",
        views.LessonCurrentView.as_view(),
        name="lesson-current",
    ),
    path("lessons/history/", LessonHistoryView.as_view(), name="lesson-history"),
    path(
        "lessons/<uuid:lesson_id>/",
        views.LessonDetailView.as_view(),
        name="lesson-detail",
    ),
    path(
        "lessons/<uuid:lesson_id>/replay/",
        LessonReplayView.as_view(),
        name="lesson-replay",
    ),
    path("lessons/<uuid:lesson_id>/ready/", LessonReadyView.as_view(), name="lesson-ready"),
    path("lessons/<uuid:lesson_id>/mission/confirm/", LessonMissionConfirmView.as_view(), name="lesson-mission-confirm"),
    path(
        "lessons/<uuid:lesson_id>/drills/<str:drill_id>/answer/",
        views.DrillAnswerView.as_view(),
        name="drill-answer",
    ),
]
