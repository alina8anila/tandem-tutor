"""Статичні тексти й банк фраз для калібрування.

Використовуються, коли Gemini недоступний, а також у мок-режимі.
"""

INTRO = (
    "Це не іспит. Відповідай як завгодно — можна писати з помилками "
    "або пропустити будь-який крок."
)

STEP_PROMPTS = {
    1: {
        "title": "Крок 1",
        "text": (
            "Напиши все, що ти вже знаєш цією мовою — слова, фрази, вітання. "
            "Можна з помилками."
        ),
        "fields": 1,
    },
    2: {
        "title": "Крок 2",
        "text": "Переклади або вгадай зміст цих фраз.",
        "fields": 2,
    },
    3: {
        "title": "Крок 3",
        "text": (
            "Переклади речення мовою, яку вчиш. "
            "Можна окремими словами, як вийде."
        ),
        "fields": 1,
    },
}

# Фрази за мовою навчання. `step3` — речення рідною мовою, яке треба
# перекласти мовою навчання.
PHRASE_BANK = {
    "ka": {
        "phrases": [
            {
                "text": "როგორ ხარ?",
                "translation": "Як справи?",
                "transliteration": "rogor khar?",
            },
            {
                "text": "რას აპირებ საღამოს?",
                "translation": "Що ти плануєш ввечері?",
                "transliteration": "ras apireb saghamos?",
            },
        ],
        "step3": {"text": "Я йду додому.", "translation": "მე სახლში მივდივარ."},
    },
    "uk": {
        "phrases": [
            {
                "text": "Як справи?",
                "translation": "როგორ ხარ?",
                "transliteration": "yak spravy?",
            },
            {
                "text": "Що ти плануєш ввечері?",
                "translation": "რას აპირებ საღამოს?",
                "transliteration": "shcho ty planuiesh vvecheri?",
            },
        ],
        "step3": {"text": "მე სახლში მივდივარ.", "translation": "Я йду додому."},
    },
}

LOCAL_FOCUS = "Алфавіт і перші вітання"
LOCAL_TOPIC = "Знайомство та вітання"
LOCAL_NOTES = "Калібрування пропущено — починаємо з алфавіту."


def fallback_phrases(target_lang: str) -> list[dict]:
    return [dict(item) for item in PHRASE_BANK.get(target_lang, PHRASE_BANK["ka"])["phrases"]]


def step3_source(target_lang: str) -> dict:
    return dict(PHRASE_BANK.get(target_lang, PHRASE_BANK["ka"])["step3"])
