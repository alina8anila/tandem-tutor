"""Перевірка відповідей: local-first, AI-fallback і кеш вердиктів."""

import hashlib
import logging
import re
import unicodedata
from datetime import timedelta

from django.conf import settings
from django.core.cache import caches
from django.utils import timezone

from tutor.services.ai import checks as ai_checks
from tutor.services.languages import teaching_language

logger = logging.getLogger(__name__)

CORRECT_FEEDBACK = {"uk": "Правильно!", "ka": "სწორია!", "en": "Correct!"}

APOSTROPHES = {"\u2019": "'", "\u2018": "'", "\u02bc": "'", "`": "'", "\u00b4": "'"}
STRESS_MARKS = {"\u0301", "\u0341"}

VERDICT_TTL = getattr(settings, "DRILL_VERDICT_TTL", 60 * 60 * 24 * 30)
AI_FALLBACK_LIMIT = getattr(settings, "DRILL_AI_PER_MINUTE", 20)


class CheckError(Exception):
    def __init__(self, detail: str, status: int = 400, code: str = "check_error"):
        super().__init__(detail)
        self.detail = detail
        self.status = status
        self.code = code


# Romanizations cover the variants usually displayed to beginners. Gemini can
# still evaluate other conventions when the local forms do not match.
UK_LETTERS = dict(zip(
    "абвгґдежзийклмнопрстуфхцчшщьюяєії",
    ("a", "b", "v", "h", "g", "d", "e", "zh", "z", "y", "i", "k", "l",
     "m", "n", "o", "p", "r", "s", "t", "u", "f", "kh", "ts", "ch", "sh",
     "shch", "", "iu", "ia", "ie", "i", "i"),
))
KA_LETTERS = dict(zip(
    "აბგდევზთიკლმნოპჟრსტუფქღყშჩცძწჭხჯჰ",
    ("a", "b", "g", "d", "e", "v", "z", "t", "i", "k", "l", "m", "n",
     "o", "p", "zh", "r", "s", "t", "u", "p", "k", "gh", "q", "sh", "ch",
     "ts", "dz", "ts", "ch", "kh", "j", "h"),
))


def is_romanized(value: str) -> bool:
    letters = [char for char in value if char.isalpha()]
    return bool(letters) and all(unicodedata.name(char, "").startswith("LATIN ") for char in letters)


def expected_language(user, drill):
    return user.native_lang if drill["type"] == "translate_to_native" else user.target_lang


def answer_points(is_correct, answer, language):
    if not is_correct:
        return 0
    return 0.5 if language in {"uk", "ka"} and is_romanized(answer) else 1


def _romanizations(value, language):
    letters = UK_LETTERS if language == "uk" else KA_LETTERS
    replacements = (
        ({}, {"г": "g", "й": "y", "ю": "yu", "я": "ya", "є": "ye", "ї": "yi"},
         {"й": "y", "ю": "yu", "я": "ya", "є": "ye", "ї": "yi"})
        if language == "uk" else ({}, {"ყ": "k", "ხ": "x"})
    )
    return {
        "".join(variant.get(char, letters.get(char, char)) for char in value)
        for variant in replacements
    }


def _normalize_romanized(value, language):
    decomposed = unicodedata.normalize("NFD", value)
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return normalize_answer(plain.replace("-", " "), language).replace("'", "")


# --- Нормалізація ------------------------------------------------------------


def normalize_answer(value: str, lang: str = "") -> str:
    """Стабільне порівняння: регістр, пунктуація, пробіли, апострофи."""
    text = unicodedata.normalize("NFC", str(value or "")).lower()
    if lang == "uk":
        text = "".join(char for char in text if char not in STRESS_MARKS)
    text = "".join(APOSTROPHES.get(char, char) for char in text)

    cleaned = []
    for char in text:
        category = unicodedata.category(char)
        if char.isalnum() or char in "'-":
            cleaned.append(char)
        elif category.startswith("M"):
            # Діакритика всередині слова (напр., грузинські/українські знаки).
            cleaned.append(char)
        else:
            cleaned.append(" ")
    text = " ".join("".join(cleaned).split())
    return re.sub(r"\s*'\s*", "'", text)


def levenshtein(left: str, right: str) -> int:
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    if len(left) < len(right):
        left, right = right, left

    previous = list(range(len(right) + 1))
    for i, left_char in enumerate(left, start=1):
        current = [i]
        for j, right_char in enumerate(right, start=1):
            insert = current[j - 1] + 1
            delete = previous[j] + 1
            change = previous[j - 1] + (left_char != right_char)
            current.append(min(insert, delete, change))
        previous = current
    return previous[-1]


def _close_enough(answer: str, candidate: str) -> bool:
    if answer == candidate:
        return True
    words = max(len(answer.split()), len(candidate.split()))
    threshold = 1 if words <= 1 else 2
    return levenshtein(answer, candidate) <= threshold


def local_match(drill: dict, answer: str, target_lang: str, *, fuzzy_transliteration=False) -> dict | None:
    """Локальний збіг. Для калібрування можна врахувати друкарські помилки в латинці."""
    normalized = normalize_answer(answer, target_lang)
    if not normalized:
        return None
    candidates = drill.get("accepted_answers") or []
    if target_lang in {"uk", "ka"} and is_romanized(normalized):
        normal_roman = _normalize_romanized(normalized, target_lang)
        romanized_candidates = set(drill.get("accepted_transliterations") or [])
        for candidate in candidates:
            romanized_candidates.update(_romanizations(normalize_answer(candidate, target_lang), target_lang))
        romanized_candidates = {
            _normalize_romanized(candidate, target_lang) for candidate in romanized_candidates
        }
        matched = normal_roman in romanized_candidates or (
            fuzzy_transliteration and any(
                len(candidate.replace(" ", "")) >= 5 and _close_enough(normal_roman, candidate)
                for candidate in romanized_candidates
            )
        )
    else:
        matched = any(
            canonical and _close_enough(normalized, canonical)
            for candidate in candidates
            if not (target_lang in {"uk", "ka"} and is_romanized(candidate))
            if (canonical := normalize_answer(candidate, target_lang))
        )
    if matched:
        return {
            "is_correct": True,
            "feedback": "Правильно!",
            "corrected_version": "",
            "checked_by": "local",
        }
    return None


# --- AI-fallback -------------------------------------------------------------


def _verdict_key(participant_id, drill_id: str, normalized: str, explanation_lang: str) -> str:
    raw = f"v3:{participant_id}:{drill_id}:{explanation_lang}:{normalized}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def allow_ai(user) -> bool:
    cache = caches["default"]
    minute = timezone.now().strftime("%Y%m%d%H%M")
    key = f"drill_ai:{user.pk}:{minute}"
    try:
        if cache.add(key, 1, 60):
            return True
        return cache.incr(key) <= AI_FALLBACK_LIMIT
    except Exception:  # noqa: BLE001 - dummy/incr-несумісний бекенд
        return True


def _normalize_verdict(raw: dict) -> dict:
    return {
        "is_correct": bool(raw.get("is_correct")),
        "feedback": str(raw.get("feedback") or "").strip()
        or ("Правильно!" if raw.get("is_correct") else "Спробуй ще раз."),
        "corrected_version": str(raw.get("corrected_version") or "").strip(),
        "checked_by": "ai",
    }


def check_answer(participant, drill: dict, answer: str) -> dict:
    """Локальний збіг → AI-fallback (кеш + ліміт). Кидає CheckError."""
    user = participant.user
    answer_lang = expected_language(user, drill)
    normalized = normalize_answer(answer, answer_lang)
    if not normalized:
        raise CheckError("Відповідь порожня", code="answer_empty")

    language = teaching_language(user.native_lang)
    local = local_match(drill, answer, answer_lang)
    if local:
        local["feedback"] = CORRECT_FEEDBACK[language]
        return local

    key = _verdict_key(participant.pk, drill["id"], normalized, language)
    cached = (
        participant.attempts.filter(
            verdict_key=key,
            created_at__gte=timezone.now() - timedelta(seconds=VERDICT_TTL),
        )
        .order_by("created_at", "pk")
        .values("is_correct", "feedback", "corrected_version")
        .first()
    )
    if cached is not None:
        return _normalize_verdict(cached)

    if not allow_ai(user):
        raise CheckError(
            "Забагато перевірок за хвилину. Спробуй ще раз за мить.",
            status=429,
            code="check_throttled",
        )

    try:
        raw, _model = ai_checks.evaluate_drill(
            drill=drill,
            answer=answer,
            target_lang=user.target_lang,
            native_lang=user.native_lang,
            explanation_lang=language,
        )
    except Exception as exc:  # noqa: BLE001 - AIError та похідні
        logger.warning("Drill AI check failed: %s", type(exc).__name__)
        raise

    verdict = _normalize_verdict(raw)
    if not verdict["is_correct"] and not verdict["corrected_version"]:
        answers = drill["accepted_answers"]
        verdict["corrected_version"] = next((item for item in answers if not is_romanized(item)), answers[0])
    verdict["cache_key"] = key
    return verdict
