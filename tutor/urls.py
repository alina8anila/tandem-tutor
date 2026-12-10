from django.urls import path

from tutor import views

app_name = "tutor"

urlpatterns = [
    path("health/", views.health, name="health"),
]
