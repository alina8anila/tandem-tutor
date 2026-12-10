"""Детермінований мок AI: тести й локальна робота без ключа."""

from tutor.models import normalize_word
from tutor.services.ai.phrases import fallback_phrases

MOCK_MODEL = "mock"

# Демо-словник для впізнавання слів з кроку 1 (target → native).
DEMO_WORDS = {
    "ka": {
        "გამარჯობა": ("привіт", "gamarjoba"),
        "მადლობა": ("дякую", "madloba"),
        "კი": ("так", "ki"),
        "არა": ("ні", "ara"),
        "სახლი": ("дім", "sakhli"),
    },
    "uk": {
        "привіт": ("გამარჯობა", "pryvit"),
        "дякую": ("მადლობა", "diakuiu"),
        "так": ("კი", "tak"),
        "ні": ("არა", "ni"),
        "дім": ("სახლი", "dim"),
    },
}


def generate_phrases(*, target_lang: str, **_ignored) -> list[dict]:
    return fallback_phrases(target_lang)


def _split_words(text: str) -> list[str]:
    cleaned = text.replace("\n", ",").replace(";", ",").replace(".", ",")
    return [part.strip() for part in cleaned.split(",") if part.strip()]


def evaluate(
    *,
    target_lang: str,
    known_text: str = "",
    answers_by_step: dict,
    **_ignored,
) -> dict:
    known_words = []
    seen = set()
    dictionary = DEMO_WORDS.get(target_lang, {})
    for raw in _split_words(known_text):
        key = normalize_word(raw)
        if not key or key in seen or key not in dictionary:
            continue
        seen.add(key)
        native, transliteration = dictionary[key]
        known_words.append(
            {
                "word_target": raw,
                "word_native": native,
                "transliteration": transliteration,
            }
        )

    answered = sum(
        1
        for answers in answers_by_step.values()
        for answer in answers
        if (answer or "").strip()
    )
    if answered == 0:
        level = "A0.0"
    elif answered == 1:
        level = "A0.1"
    elif answered <= 3:
        level = "A0.2"
    else:
        level = "A0.3"

    return {
        "cefr_level": level,
        "known_words": known_words,
        "starting_focus": "Базові вітання та прості питання",
        "recommended_topic": "Знайомство та вітання",
        "placement_notes": "Демо-оцінка (мок): відповіді не надсилалися в Gemini.",
    }
