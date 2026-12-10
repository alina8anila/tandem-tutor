from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from tutor.models import Room
from tutor.serializers import RoomSerializer

User = get_user_model()

OPPOSITE = {"uk": "ka", "ka": "uk"}


class PartnerSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "display_name", "target_lang", "cefr_level")


class UserSerializer(serializers.ModelSerializer):
    room = RoomSerializer(read_only=True)
    partner = serializers.SerializerMethodField()
    next_screen = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "display_name",
            "target_lang",
            "native_lang",
            "explanation_lang",
            "script_literacy",
            "cefr_level",
            "level_updated_at",
            "starting_focus",
            "recommended_topic",
            "is_calibrated",
            "survey_completed_at",
            "next_screen",
            "room",
            "partner",
        )
        read_only_fields = fields

    def get_partner(self, obj):
        partner = obj.partner
        return PartnerSerializer(partner).data if partner else None

    def get_next_screen(self, obj) -> str:
        if not obj.survey_completed_at:
            return "survey"
        if not obj.is_calibrated:
            return "calibration"
        return "home"


class RegisterSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True)
    display_name = serializers.CharField(
        max_length=50, required=False, allow_blank=True, default=""
    )
    target_lang = serializers.ChoiceField(
        choices=list(OPPOSITE.keys()), required=False
    )
    explanation_lang = serializers.ChoiceField(
        choices=["uk", "ka", "en"], required=False
    )
    invite_code = serializers.CharField(
        max_length=8, required=False, allow_blank=True, default=""
    )

    def validate_username(self, value):
        value = value.strip()
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("This username is already taken.")
        return value

    def validate_password(self, value):
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages)) from exc
        return value

    def validate(self, attrs):
        code = (attrs.get("invite_code") or "").strip().upper()
        attrs["invite_code"] = code

        if code:
            try:
                room = Room.objects.get(invite_code=code)
            except Room.DoesNotExist:
                raise serializers.ValidationError(
                    {"invite_code": "The invite code is invalid."}
                ) from None
            if room.members.count() >= 2:
                raise serializers.ValidationError(
                    {"invite_code": "This room is already full."}
                )
            attrs["room"] = room
        else:
            # Публічної реєстрації немає: перший користувач створює кімнату,
            # усі наступні приєднуються лише за інвайтом.
            if User.objects.exists():
                raise PermissionDenied("An invite code is required to sign up.")
            if not attrs.get("target_lang"):
                raise serializers.ValidationError(
                    {"target_lang": "Choose a language to learn."}
                )
        return attrs

    def create(self, validated_data):
        invite_code = validated_data.get("invite_code")
        username = validated_data["username"]
        password = validated_data["password"]
        display_name = validated_data.get("display_name", "")
        explanation_lang = validated_data.get("explanation_lang")

        with transaction.atomic():
            if invite_code:
                # Блокуємо кімнату, щоб двоє не приєдналися одночасно.
                room = Room.objects.select_for_update().get(invite_code=invite_code)
                if room.members.count() >= 2:
                    raise serializers.ValidationError(
                        {"invite_code": "This room is already full."}
                    )
                # Мову навчання визначає пара, а не клієнт.
                target_lang = room.lang_b
            else:
                if User.objects.exists():
                    raise PermissionDenied("An invite code is required to sign up.")
                target_lang = validated_data["target_lang"]
                room = Room.objects.create(
                    lang_a=target_lang, lang_b=OPPOSITE[target_lang]
                )

            native_lang = OPPOSITE[target_lang]
            user = User.objects.create_user(
                username=username,
                password=password,
                display_name=display_name,
                room=room,
                target_lang=target_lang,
                native_lang=native_lang,
                explanation_lang=explanation_lang or native_lang,
            )

        refresh = RefreshToken.for_user(user)
        return {
            "user": user,
            "access": str(refresh.access_token),
            "refresh": str(refresh),
        }


class LoginSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        data["user"] = UserSerializer(self.user).data
        return data


class ProfileUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("display_name", "explanation_lang", "script_literacy")
