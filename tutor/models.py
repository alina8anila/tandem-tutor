import secrets
import uuid

from django.db import models

# Без неоднозначних символів (0/O, 1/I/L).
INVITE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
INVITE_LENGTH = 8


def generate_invite_code() -> str:
    return "".join(secrets.choice(INVITE_ALPHABET) for _ in range(INVITE_LENGTH))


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
