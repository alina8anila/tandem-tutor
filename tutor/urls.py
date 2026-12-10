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
]
