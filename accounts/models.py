import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Кастомний користувач: мова навчання визначається при реєстрації."""

    class TargetLang(models.TextChoices):
        UK = "uk", "Українська"
        KA = "ka", "Грузинська"

    class ExplanationLang(models.TextChoices):
        UK = "uk", "Українська"
        KA = "ka", "Грузинська"
        EN = "en", "English"

    class ScriptLiteracy(models.TextChoices):
        FLUENT = "fluent", "Так, вільно"
        SOME = "some", "Трохи"
        NONE = "none", "Взагалі ні"

    id = models.UUIDField(default=uuid.uuid4, primary_key=True, editable=False)
    display_name = models.CharField(max_length=50, blank=True)
    room = models.ForeignKey(
        "tutor.Room",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="members",
    )
    # target_lang обирається на реєстрації; native_lang виводиться з нього.
    native_lang = models.CharField(max_length=5, blank=True)
    target_lang = models.CharField(max_length=5, blank=True)
    explanation_lang = models.CharField(
        max_length=5,
        choices=ExplanationLang.choices,
        default=ExplanationLang.EN,
    )
    script_literacy = models.CharField(
        max_length=10,
        choices=ScriptLiteracy.choices,
        default=ScriptLiteracy.NONE,
    )
    # Формат A0.0–C1.9, крок 0.1 (валідація в сервісі рівня, не в БД).
    cefr_level = models.CharField(max_length=6, default="A0.0")
    level_updated_at = models.DateTimeField(null=True, blank=True)
    starting_focus = models.TextField(blank=True)
    recommended_topic = models.CharField(max_length=200, blank=True)
    is_calibrated = models.BooleanField(default=False)
    survey_completed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return self.display_name or self.username

    @property
    def partner(self):
        if not self.room_id:
            return None
        return self.room.members.exclude(pk=self.pk).first()

    def save(self, *args, **kwargs):
        if not self.native_lang and self.target_lang:
            self.native_lang = "uk" if self.target_lang == "ka" else "ka"
        super().save(*args, **kwargs)
