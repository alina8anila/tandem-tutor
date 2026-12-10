"""Статичні тексти й банк фраз для калібрування.

Використовуються, коли Gemini недоступний, а також у мок-режимі.
"""

from tutor.services.languages import teaching_language

STEP_FIELDS = {1: 1, 2: 2, 3: 1}

CALIBRATION_COPY = {
    "uk": {
        "intro": "Це не іспит. Можна помилятися або пропустити будь-який крок.",
        "step": "Крок",
        "prompts": [
            "Напиши слова, фрази чи вітання, які вже знаєш мовою навчання.",
            "Переклади або вгадай зміст цих фраз.",
            "Переклади речення мовою, яку вчиш. Можна писати окремими словами.",
        ],
        "starting_focus": "Абетка й перші вітання",
        "recommended_topic": "Знайомство та вітання",
        "placement_notes": "Калібрування пропущено. Почни з абетки.",
        "mock_notes": "Почни з простих вітань і коротких запитань.",
    },
    "ka": {
        "intro": "ეს გამოცდა არ არის. შეცდომები დასაშვებია და შეგიძლია ნებისმიერი ნაბიჯი გამოტოვო.",
        "step": "ნაბიჯი",
        "prompts": [
            "დაწერე სიტყვები, ფრაზები ან მისალმებები, რომლებიც შესასწავლ ენაზე უკვე იცი.",
            "თარგმნე ეს ფრაზები ან გამოიცანი მათი მნიშვნელობა.",
            "თარგმნე წინადადება შესასწავლ ენაზე. შეგიძლია ცალკეული სიტყვებიც დაწერო.",
        ],
        "starting_focus": "ანბანი და პირველი მისალმებები",
        "recommended_topic": "გაცნობა და მისალმება",
        "placement_notes": "დონის შემოწმება გამოტოვე. ანბანით დაიწყე.",
        "mock_notes": "დაიწყე მარტივი მისალმებებითა და მოკლე კითხვებით.",
    },
    "en": {
        "intro": "This is a placement check. Mistakes are fine, and you can skip any step.",
        "step": "Step",
        "prompts": [
            "Write any words, phrases or greetings you already know in the language you’re learning.",
            "Translate these phrases or guess what they mean.",
            "Translate the sentence into the language you’re learning. Single words are fine.",
        ],
        "starting_focus": "The alphabet and basic greetings",
        "recommended_topic": "Introductions and greetings",
        "placement_notes": "You skipped the placement check. Start with the alphabet.",
        "mock_notes": "Start with basic greetings and short questions.",
    },
}


def calibration_copy(native_lang):
    return CALIBRATION_COPY[teaching_language(native_lang)]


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

def fallback_phrases(target_lang: str) -> list[dict]:
    return [dict(item) for item in PHRASE_BANK.get(target_lang, PHRASE_BANK["ka"])["phrases"]]


def step3_source(target_lang: str) -> dict:
    return dict(PHRASE_BANK.get(target_lang, PHRASE_BANK["ka"])["step3"])
