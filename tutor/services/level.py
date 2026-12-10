"""Рівень CEFR у форматі A0.0–C1.9 (крок 0.1)."""

import re

LEVEL_RE = re.compile(r"^([ABC])([0-2])\.(\d)$")
LETTERS = "ABC"

MIN_LEVEL = "A0.0"
MAX_LEVEL = "C1.9"
MAX_CALIBRATION_LEVEL = "B1.0"


def is_valid_level(value: str) -> bool:
    match = LEVEL_RE.match((value or "").strip().upper())
    if not match:
        return False
    letter, decade, _ = match.groups()
    # C2.x не існує: шкала закінчується на C1.9.
    return not (letter == "C" and decade == "2")


def parse_level(value: str) -> int | None:
    """Повертає порядковий номер рівня (A0.0 = 0) або None."""
    match = LEVEL_RE.match((value or "").strip().upper())
    if not match:
        return None
    letter, decade, tenth = match.groups()
    if letter == "C" and decade == "2":
        return None
    return (LETTERS.index(letter) * 3 + int(decade)) * 10 + int(tenth)


def format_level(ordinal: int) -> str:
    ordinal = max(0, min(ordinal, parse_level(MAX_LEVEL)))
    letter = LETTERS[ordinal // 30]
    decade = (ordinal % 30) // 10
    tenth = ordinal % 10
    return f"{letter}{decade}.{tenth}"


def clamp_level(value: str, maximum: str = MAX_LEVEL) -> str:
    """Валідний рівень у межах A0.0–maximum; невалідний → A0.0."""
    ordinal = parse_level(value)
    if ordinal is None:
        return MIN_LEVEL
    return format_level(min(ordinal, parse_level(maximum)))
