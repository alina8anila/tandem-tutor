from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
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
    streak_days = serializers.SerializerMethodField()

    def get_streak_days(self, room):
        if room.last_streak_date is None or room.last_streak_date < timezone.localdate() - timedelta(days=1):
            return 0
        return room.streak_days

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


class SurveySerializer(serializers.Serializer):
    script_literacy = serializers.ChoiceField(choices=User.ScriptLiteracy.choices)
    explanation_lang = serializers.ChoiceField(
        choices=User.ExplanationLang.choices, required=False
    )


class CalibrationAnswerSerializer(serializers.Serializer):
    step = serializers.IntegerField(min_value=1, required=False)
    revise = serializers.BooleanField(default=False)
    revision = serializers.CharField(max_length=64, required=False)
    answers = serializers.ListField(
        child=serializers.CharField(max_length=2000, allow_blank=True),
        required=False,
        max_length=20,
    )
    topics = serializers.ListField(
        child=serializers.CharField(max_length=200, allow_blank=True),
        required=False,
        max_length=12,
    )
