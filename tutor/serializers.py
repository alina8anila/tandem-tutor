from django.contrib.auth import get_user_model
from rest_framework import serializers

from tutor.models import Room

User = get_user_model()


class RoomMemberSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "display_name", "target_lang", "cefr_level")


class RoomSerializer(serializers.ModelSerializer):
    members = RoomMemberSerializer(many=True, read_only=True)
    is_full = serializers.BooleanField(read_only=True)

    class Meta:
        model = Room
        fields = (
            "id",
            "invite_code",
            "lang_a",
            "lang_b",
            "streak_days",
            "last_streak_date",
            "members",
            "is_full",
            "created_at",
        )
        read_only_fields = fields
