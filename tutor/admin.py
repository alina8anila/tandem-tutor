from django.contrib import admin

from tutor.models import Room


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("invite_code", "lang_a", "lang_b", "streak_days", "created_at")
    search_fields = ("invite_code",)
    readonly_fields = ("id", "invite_code", "created_at")
