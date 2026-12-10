import secrets
import unicodedata
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

# Без неоднозначних символів (0/O, 1/I/L).
INVITE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
INVITE_LENGTH = 8


def generate_invite_code() -> str:
    return "".join(secrets.choice(INVITE_ALPHABET) for _ in range(INVITE_LENGTH))


def normalize_word(value: str) -> str:
    """Ключ для дедуплікації: без регістру, пунктуації та зайвих пробілів."""
    text = unicodedata.normalize("NFC", value or "").strip().lower()
    text = "".join(
        char for char in text if not unicodedata.category(char).startswith("P")
    )
    return " ".join(text.split())


class Room(models.Model):
    """Спільна кімната пари."""

    class Language(models.TextChoices):
        UK = "uk", "Українська"
        KA = "ka", "Грузинська"

    id = models.UUIDField(default=uuid.uuid4, primary_key=True, editable=False)
    invite_code = models.CharField(
        max_length=INVITE_LENGTH, unique=True, db_index=True, editable=False
    )
    lang_a = models.CharField(max_length=5, choices=Language.choices)
    lang_b = models.CharField(max_length=5, choices=Language.choices)
    streak_days = models.PositiveIntegerField(default=0)
    last_streak_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Room {self.invite_code} ({self.lang_a}/{self.lang_b})"

    @property
    def is_full(self) -> bool:
        return self.members.count() >= 2

    def rotate_invite(self) -> str:
        """Новий інвайт-код, поки кімната не заповнена."""
        for _ in range(20):
            code = generate_invite_code()
            if not Room.objects.filter(invite_code=code).exists():
                self.invite_code = code
                self.save(update_fields=["invite_code"])
                return code
        raise RuntimeError(  # pragma: no cover
            "Не вдалося згенерувати унікальний інвайт-код"
        )

    def save(self, *args, **kwargs):
        if not self.invite_code:
            for _ in range(20):
                code = generate_invite_code()
                if not Room.objects.filter(invite_code=code).exists():
                    self.invite_code = code
                    break
            else:  # pragma: no cover - практично недосяжно
                raise RuntimeError("Не вдалося згенерувати унікальний інвайт-код")
        super().save(*args, **kwargs)


class CalibrationSession(models.Model):
    """Одна сесія калібрувального діалогу (3 кроки)."""

    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "У процесі"
        COMPLETED = "completed", "Завершено"
        FAILED = "failed", "Помилка"

    id = models.UUIDField(default=uuid.uuid4, primary_key=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="calibrations",
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.IN_PROGRESS
    )
    step = models.PositiveSmallIntegerField(default=1)  # 1..3
    # [{"step": 1, "answers": ["..."]}, ...]
    answers = models.JSONField(default=list, blank=True)
    # Фрази кроку 2, згенеровані наперед: [{"text", "translation", "transliteration"}]
    questions = models.JSONField(default=list, blank=True)
    result = models.JSONField(null=True, blank=True)
    ai_model = models.CharField(max_length=50, blank=True)
    prompt_version = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(status="in_progress"),
                name="one_active_calibration_per_user",
            )
        ]

    def __str__(self) -> str:
        return f"Calibration {self.user_id} ({self.status}, step {self.step})"


class Vocabulary(models.Model):
    """Індивідуальний словник учасника."""

    class Status(models.TextChoices):
        KNOWN = "known", "Знаю"
        LEARNING = "learning", "Вчу"
        LEARNED = "learned", "Засвоєно"

    class Source(models.TextChoices):
        CALIBRATION = "calibration", "Калібрування"
        LESSON = "lesson", "Урок"
        SOS = "sos", "SOS"
        MANUAL = "manual", "Вручну"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="vocabulary",
    )
    word_target = models.CharField(max_length=200)
    word_key = models.CharField(max_length=200, db_index=True)
    word_native = models.CharField(max_length=200, blank=True)
    transliteration = models.CharField(max_length=200, blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.LEARNING
    )
    source = models.CharField(
        max_length=12, choices=Source.choices, default=Source.LESSON
    )
    times_practiced = models.PositiveIntegerField(default=0)
    times_correct = models.PositiveIntegerField(default=0)
    last_practiced = models.DateTimeField(null=True, blank=True)
    next_review_at = models.DateTimeField(null=True, blank=True)
    interval_days = models.PositiveIntegerField(default=0)
    ease = models.FloatField(default=2.5)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["user", "word_key"], name="unique_word_per_user"
            )
        ]

    def __str__(self) -> str:
        return f"{self.word_target} ({self.status})"

    def save(self, *args, **kwargs):
        self.word_key = normalize_word(self.word_target)
        super().save(*args, **kwargs)
