from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from accounts.models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    ordering = ("-date_joined",)
    list_display = (
        "username",
        "display_name",
        "target_lang",
        "cefr_level",
        "room",
        "is_calibrated",
        "is_staff",
    )
    list_filter = ("target_lang", "explanation_lang", "script_literacy", "is_calibrated")
    search_fields = ("username", "display_name", "email")
    fieldsets = DjangoUserAdmin.fieldsets + (
        (
            "Навчання",
            {
                "fields": (
                    "display_name",
                    "room",
                    "native_lang",
                    "target_lang",
                    "explanation_lang",
                    "script_literacy",
                    "cefr_level",
                    "level_updated_at",
                    "starting_focus",
                    "recommended_topic",
                    "is_calibrated",
                    "survey_completed_at",
                ),
            },
        ),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        (
            "Навчання",
            {
                "fields": (
                    "display_name",
                    "target_lang",
                    "explanation_lang",
                    "script_literacy",
                ),
            },
        ),
    )
