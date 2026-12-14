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
    """Одна сесія калібрувального діалогу."""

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
    step = models.PositiveSmallIntegerField(default=1)
    # [{"step": 1, "answers": ["..."]}, ...]
    answers = models.JSONField(default=list, blank=True)
    # Завдання, правильні варіанти й рівень складності.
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
    review_state = models.JSONField(default=dict, blank=True)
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


class VocabularyReview(models.Model):
    class Result(models.TextChoices):
        AGAIN = "again", "Ще раз"
        HARD = "hard", "Важко"
        GOOD = "good", "Добре"
        EASY = "easy", "Легко"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    word = models.ForeignKey(Vocabulary, on_delete=models.CASCADE, related_name="reviews")
    result = models.CharField(max_length=5, choices=Result.choices)
    reviewed_on = models.DateField()

    class Meta:
        indexes = [models.Index(fields=["word", "reviewed_on"], name="vocab_review_word_day_idx")]


class Lesson(models.Model):
    """Спільний урок пари. Один активний урок на кімнату."""

    class Status(models.TextChoices):
        GENERATING = "generating", "Генерується"
        READY = "ready", "Готовий"
        ACTIVE = "active", "У процесі"
        COMPLETED = "completed", "Завершено"
        FAILED = "failed", "Помилка"
        ABANDONED = "abandoned", "Покинуто"

    ACTIVE_STATUSES = (Status.GENERATING, Status.READY, Status.ACTIVE)

    id = models.UUIDField(default=uuid.uuid4, primary_key=True, editable=False)
    room = models.ForeignKey(
        Room, on_delete=models.CASCADE, related_name="lessons"
    )
    solo_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
        related_name="solo_lessons",
    )
    # Канонічна назва теми (українською) для адмінки; повний переклад —
    # у shared_json: {"topic": {"uk": ..., "ka": ...}, ...}
    topic = models.CharField(max_length=200)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.GENERATING
    )
    shared_json = models.JSONField(default=dict, blank=True)
    ai_model = models.CharField(max_length=50, blank=True)
    prompt_version = models.CharField(max_length=20, blank=True)
    schema_version = models.CharField(max_length=10, default="3")
    error_code = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["room"],
                condition=Q(solo_user__isnull=True, status__in=["generating", "ready", "active"]),
                name="one_active_lesson_per_room",
            ),
            models.UniqueConstraint(
                fields=["solo_user"],
                condition=Q(status__in=["generating", "ready", "active"]),
                name="one_active_solo_lesson_per_user",
            )
        ]

    def __str__(self) -> str:
        return f"Lesson {self.topic} ({self.status})"


class LessonRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Очікує"
        USED = "used", "Використано"
        DISCARDED = "discarded", "Відхилено"

    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="lesson_requests")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_requests")
    prompt = models.CharField(max_length=120)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    lesson = models.ForeignKey(Lesson, null=True, blank=True, on_delete=models.SET_NULL, related_name="topic_requests")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["room", "user"], condition=Q(status="pending"), name="one_pending_topic_per_room_user",
            ),
        ]


class LessonParticipant(models.Model):
    """Персональна частина уроку: контент, прогрес, готовність."""

    lesson = models.ForeignKey(
        Lesson, on_delete=models.CASCADE, related_name="participants"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="lesson_parts",
    )
    # Повний AI-вихід, включно з accepted_answers (клієнту не віддаємо).
    lesson_json = models.JSONField(default=dict)
    level_before = models.CharField(max_length=6, blank=True)
    is_ready = models.BooleanField(default=False)
    ready_at = models.DateTimeField(null=True, blank=True)
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    practice_round = models.PositiveIntegerField(default=1)
    # Час завершення першого проходження вправ, до підтвердження місії.
    training_completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["lesson", "user"], name="unique_lesson_participant"
            )
        ]

    def __str__(self) -> str:
        return f"{self.user_id} @ {self.lesson_id}"


class DrillAttempt(models.Model):
    """Кожна перевірка відповіді у вправі."""

    class CheckedBy(models.TextChoices):
        LOCAL = "local", "Локально"
        AI = "ai", "AI"

    participant = models.ForeignKey(
        LessonParticipant, on_delete=models.CASCADE, related_name="attempts"
    )
    drill_id = models.CharField(max_length=16)
    practice_round = models.PositiveIntegerField(default=1)
    answer = models.TextField()
    is_correct = models.BooleanField()
    feedback = models.TextField(blank=True)
    corrected_version = models.TextField(blank=True)
    verdict_key = models.CharField(max_length=64, blank=True, db_index=True)
    checked_by = models.CharField(max_length=5, choices=CheckedBy.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [
            models.Index(
                fields=["participant", "created_at"],
                name="drill_participant_created_idx",
            )
        ]

    def __str__(self) -> str:
        return f"{self.drill_id}: {'ok' if self.is_correct else 'miss'}"
