from django.contrib import admin

from tutor.models import CalibrationSession, Room, Vocabulary


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("invite_code", "lang_a", "lang_b", "streak_days", "created_at")
    search_fields = ("invite_code",)
    readonly_fields = ("id", "invite_code", "created_at")


@admin.register(CalibrationSession)
class CalibrationSessionAdmin(admin.ModelAdmin):
    list_display = ("user", "status", "step", "ai_model", "created_at", "completed_at")
    list_filter = ("status", "ai_model")
    search_fields = ("user__username", "user__display_name")
    readonly_fields = ("id", "created_at", "completed_at")


@admin.register(Vocabulary)
class VocabularyAdmin(admin.ModelAdmin):
    list_display = ("word_target", "word_native", "user", "status", "source", "created_at")
    list_filter = ("status", "source", "user__target_lang")
    search_fields = ("word_target", "word_native", "user__username")
    readonly_fields = ("created_at",)
