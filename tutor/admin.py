from django.contrib import admin

from tutor.models import (
    CalibrationSession,
    DrillAttempt,
    Lesson,
    LessonParticipant,
    Room,
    Vocabulary,
)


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


class LessonParticipantInline(admin.TabularInline):
    model = LessonParticipant
    extra = 0
    readonly_fields = ("created_at", "training_completed_at")


@admin.register(Lesson)
class LessonAdmin(admin.ModelAdmin):
    list_display = ("topic", "room", "status", "ai_model", "created_at", "ready_at")
    list_filter = ("status", "ai_model")
    search_fields = ("topic", "room__invite_code")
    readonly_fields = ("id", "created_at", "ready_at", "completed_at")
    inlines = (LessonParticipantInline,)


@admin.register(LessonParticipant)
class LessonParticipantAdmin(admin.ModelAdmin):
    list_display = ("user", "lesson", "level_before", "is_ready", "is_completed")
    list_filter = ("is_ready", "is_completed")
    search_fields = ("user__username", "lesson__topic")
    readonly_fields = ("created_at", "ready_at", "completed_at", "training_completed_at")


@admin.register(DrillAttempt)
class DrillAttemptAdmin(admin.ModelAdmin):
    list_display = ("drill_id", "participant", "is_correct", "checked_by", "created_at")
    list_filter = ("is_correct", "checked_by")
    search_fields = ("drill_id", "participant__user__username")
    readonly_fields = ("created_at",)
