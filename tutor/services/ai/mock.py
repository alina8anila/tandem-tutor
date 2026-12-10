"""Детермінований мок AI: тести й локальна робота без ключа."""

from copy import deepcopy

from tutor.models import normalize_word
from tutor.services.ai.phrases import calibration_copy, fallback_phrases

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
    native_lang: str = "en",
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

    copy = calibration_copy(native_lang)
    return {
        "cefr_level": level,
        "known_words": known_words,
        "starting_focus": copy["mock_notes"],
        "recommended_topic": copy["recommended_topic"],
        "placement_notes": "",
    }


# --- Урок --------------------------------------------------------------------

MOCK_THEME = {
    "topic_uk": "Кафе та замовлення",
    "topic_ka": "კაფე და შეკვეთა",
    "mission_context": "Двоє друзів у кафе вирішують, що замовити.",
    "dialogue_steps": [
        "Запитай партнера, що він хоче замовити.",
        "Назви напій, який хочеш замовити.",
        "Уточни замовлення співрозмовника або подякуй за відповідь.",
    ],
}

# Слово та короткий приклад українською, грузинською й латиницею.
CAFE_WORDS = [
    ("я хочу", "მე მინდა", "ya khochu", "me minda", "Я хочу меню.", "მე მინდა მენიუ.", "Ya khochu meniu.", "Me minda meniu."),
    ("а ти?", "შენ კი?", "a ty?", "shen ki?", "А ти що хочеш?", "შენ რა გინდა?", "A ty shcho khochesh?", "Shen ra ginda?"),
    ("кава", "ყავა", "kava", "qava", "Я хочу каву.", "მე მინდა ყავა.", "Ya khochu kavu.", "Me minda qava."),
    ("вода", "წყალი", "voda", "tsqali", "Я хочу воду.", "მე მინდა წყალი.", "Ya khochu vodu.", "Me minda tsqali."),
    ("хліб", "პური", "khlib", "puri", "Я хочу хліб.", "მე მინდა პური.", "Ya khochu khlib.", "Me minda puri."),
    ("меню", "მენიუ", "meniu", "meniu", "Я хочу меню.", "მე მინდა მენიუ.", "Ya khochu meniu.", "Me minda meniu."),
    ("рахунок", "ანგარიში", "rakhunok", "angarishi", "Я хочу рахунок.", "მე მინდა ანგარიში.", "Ya khochu rakhunok.", "Me minda angarishi."),
    ("чай", "ჩაი", "chai", "chai", "Я хочу чай.", "მე მინდა ჩაი.", "Ya khochu chai.", "Me minda chai."),
    ("молоко", "რძე", "moloko", "rdze", "Я хочу молоко.", "მე მინდა რძე.", "Ya khochu moloko.", "Me minda rdze."),
]

MOCK_GRAMMAR = {
    "uk": {
        "title": "როგორ შევუკვეთოთ უკრაინულად: «Я хочу» + არსებითი სახელი",
        "explanation": (
            "კაფეში, როცა რაღაცის შეკვეთა გინდა, დაიწყე ფრაზით «Я хочу», რაც ნიშნავს «მე მინდა». "
            "ამის შემდეგ დაასახელე სასმელი ან კერძი. "
            "უკრაინულში ამ ადგილას ბევრ მდედრობით არსებით სახელს დაბოლოება ეცვლება: «кава» ხდება «каву», ხოლო «вода» — «воду». "
            "ზოგი სიტყვა, მაგალითად «меню», ფორმას ინარჩუნებს. "
            "თავაზიანი თხოვნისთვის ფრაზის ბოლოს დაამატე «будь ласка» და გამოყავი მძიმით."
        ),
        "ideas": ["«Я хочу» + სასურველი ნივთი.", "«кава → каву», მაგრამ «меню → меню»."],
        "examples": [
            {"target": "Я хочу каву.", "native": "მე მინდა ყავა.", "transliteration": "ya khochu kavu",
             "note": "«каву» არის სიტყვა «кава»-ს ფორმა ამ წინადადებაში: დაბოლოება «-а» იცვლება «-у»-თი."},
            {"target": "Я хочу меню, будь ласка.", "native": "მე მინდა მენიუ, გთხოვთ.", "transliteration": "ya khochu meniu, bud laska",
             "note": "«меню» ისევ იმავე ფორმით იწერება, ხოლო «будь ласка» თხოვნას უფრო თავაზიანს ხდის."},
            {"target": "Я хочу воду.", "native": "მე მინდა წყალი.", "transliteration": "ya khochu vodu",
             "note": "«вода» იცვლება «воду»-დ იმავე წესით, როგორც «кава» იცვლება «каву»-დ."},
        ],
        "common_mistakes": ["თქვი «Я хочу каву», რადგან «кава» ამ წინადადებაში ფორმას იცვლის."],
    },
    "ka": {
        "title": "Як замовити грузинською: «მე მინდა» + назва страви",
        "explanation": (
            "Використовуй цю модель, коли хочеш замовити щось у кафе. "
            "Почни з «მე მინდა», що означає «я хочу», і назви страву або напій. "
            "Слово «მე» позначає «я», його можна пропустити, бо форма «მინდა» вже показує, хто хоче. "
            "У наших прикладах назви страв і напоїв зберігають словникову форму. "
            "Наприкінці можна додати «გთხოვთ», щоб зробити прохання ввічливішим."
        ),
        "ideas": ["«მე მინდა» + що саме хочеш.", "Для ввічливого прохання додай «გთხოვთ» наприкінці."],
        "examples": [
            {"target": "მე მინდა ყავა.", "native": "Я хочу каву.", "transliteration": "me minda qava",
             "note": "«ყავა» називає напій і після «მინდა» має ту саму форму, що й у словнику."},
            {"target": "მე მინდა მენიუ, გთხოვთ.", "native": "Я хочу меню, будь ласка.", "transliteration": "me minda meniu, gtkhovt",
             "note": "«გთხოვთ» додає ввічливості до прохання, а «მენიუ» називає те, що ти просиш."},
            {"target": "მე მინდა წყალი.", "native": "Я хочу воду.", "transliteration": "me minda tsqali",
             "note": "«წყალი» замінює назву попереднього напою, а фраза «მე მინდა» лишається тією самою."},
        ],
        "common_mistakes": ["У цьому реченні вживай «ყავა»: для цієї моделі не потрібно міняти форму назви напою."],
    },
}

MOCK_DRILLS = {
    "uk": [
        {
            "id": "d1",
            "type": "translate_to_target",
            "prompt": "თარგმნე უკრაინულად: «მე მინდა ყავა.»",
            "hint": "დაიწყე «Я хочу»-თი და დააკვირდი სასმელის სახელის დაბოლოებას.",
            "accepted_answers": ["я хочу каву", "хочу каву", "я хочу каву будь ласка"],
            "explanation": "«хочу»-ს შემდეგ «кава» იცვლის დაბოლოებას და იწერება «каву».",
            "vocab_refs": ["я хочу", "кава"],
        },
        {
            "id": "d2",
            "type": "fill_gap",
            "prompt": "შეავსე გამოტოვებული ადგილი: «Я хочу ___, будь ласка.»",
            "hint": "გაიხსენე, რა ჰქვია კერძების ჩამონათვალს.",
            "accepted_answers": ["меню", "меню будь ласка"],
            "explanation": "«меню» ფორმას არ იცვლის. «будь ласка» თხოვნას უფრო თავაზიანს ხდის.",
            "vocab_refs": ["я хочу"],
        },
        {
            "id": "d3",
            "type": "translate_to_native",
            "prompt": "თარგმნე ქართულად: «вода»",
            "hint": "გაიხსენე, რა ჰქვია სასმელს, რომელსაც წყურვილის მოსაკლავად სვამ.",
            "accepted_answers": ["წყალი", "წყალს"],
            "explanation": "უკრაინული სიტყვა «вода» ქართულად არის «წყალი».",
            "vocab_refs": ["вода"],
        },
    ],
    "ka": [
        {
            "id": "d1",
            "type": "translate_to_target",
            "prompt": "Переклади грузинською: «Я хочу каву.»",
            "hint": "Почни з моделі «я хочу», а назву напою візьми зі словника.",
            "accepted_answers": ["მე მინდა ყავა", "მინდა ყავა", "მე მინდა ყავა გთხოვთ"],
            "explanation": "«მე მინდა» означає «я хочу», а назва напою «ყავა» зберігає словникову форму.",
            "vocab_refs": ["მე მინდა", "ყავა"],
        },
        {
            "id": "d2",
            "type": "fill_gap",
            "prompt": "Заповни пропуск: «მე მინდა ___, გთხოვთ.»",
            "hint": "Згадай, як називають список страв у кафе.",
            "accepted_answers": ["მენიუ", "მენიუ გთხოვთ"],
            "explanation": "Після «მე მინდა» постав назву предмета, який просиш. «გთხოვთ» робить замовлення ввічливим.",
            "vocab_refs": ["მე მინდა"],
        },
        {
            "id": "d3",
            "type": "translate_to_native",
            "prompt": "Переклади українською: «წყალი»",
            "hint": "Пригадай назву напою, яким зазвичай втамовують спрагу.",
            "accepted_answers": ["вода", "води", "воду"],
            "explanation": "«წყალი» українською означає «вода». Тут потрібна словникова форма.",
            "vocab_refs": ["წყალი"],
        },
    ],
}

MOCK_MISSIONS = {
    "uk": {
        "text_target": "Напиши партнеру: «Я хочу каву, будь ласка.»",
        "text_native": "დაწერე პარტნიორს: «მე მინდა ყავა, გთხოვთ.»",
        "scenario": "Кафе",
        "hint": "Можна додати «А ти що будеш?»",
    },
    "ka": {
        "text_target": "დაწერე პარტნიორს: «მე მინდა ყავა, გთხოვთ.»",
        "text_native": "Напиши партнеру: «Я хочу каву, будь ласка.»",
        "scenario": "კაფე",
        "hint": "შეგიძლია დაამატო «შენ რას იღებ?»",
    },
}


def generate_theme(**_ignored) -> dict:
    return deepcopy(MOCK_THEME)


def generate_user_lesson(
    *, target_lang: str, word_count: int = 4, cefr_level: str = "A0.0",
    known_words=(), script_literacy="none", **_ignored,
) -> dict:
    is_uk = target_lang == "uk"
    known_keys = set(map(normalize_word, known_words))
    words = []
    for uk, ka, uk_latin, ka_latin, example_uk, example_ka, roman_uk, roman_ka in CAFE_WORDS:
        target, native = (uk, ka) if is_uk else (ka, uk)
        if normalize_word(target) in known_keys:
            continue
        words.append({
            "target": target,
            "native": native,
            "transliteration": uk_latin if is_uk else ka_latin,
            "example_target": example_uk if is_uk else example_ka,
            "example_native": example_ka if is_uk else example_uk,
            "example_transliteration": (roman_uk if is_uk else roman_ka) if script_literacy == "none" else "",
        })
        if len(words) == word_count:
            break

    grammar = deepcopy(MOCK_GRAMMAR[target_lang])
    drills = deepcopy(MOCK_DRILLS[target_lang])
    for drill, transliteration in zip(
        drills, ("", "Ya khochu ___, bud laska.", "voda") if is_uk else ("", "Me minda ___, gtkhovt.", "tsqali")
    ):
        drill["transliteration"] = transliteration if script_literacy == "none" else ""
    romanized = (
        (["ya khochu kavu", "ia khochu kavu"], ["meniu"], ["tsqali"])
        if is_uk else (["me minda qava", "minda qava"], ["meniu"], ["voda"])
    )
    for drill, answers in zip(drills, romanized):
        drill["accepted_transliterations"] = answers
    return {
        "topic_target": MOCK_THEME[f"topic_{target_lang}"],
        "topic_native": MOCK_THEME["topic_ka" if is_uk else "topic_uk"],
        "goal": "შეუკვეთე სასმელი კაფეში." if is_uk else "Замовити напій у кафе.",
        "grammar": grammar,
        "vocabulary": words,
        "drills": drills,
        "live_mission": dict(MOCK_MISSIONS[target_lang]),
        "estimated_minutes": 8,
        "cefr_level": cefr_level,
    }


def evaluate_drill(
    *,
    accepted_answers: list[str],
    explanation_lang: str = "en",
    **_ignored,
) -> dict:
    corrected = (accepted_answers or [""])[0]
    return {
        "is_correct": False,
        "feedback": {
            "uk": "Поки що не те. Зверни увагу на підказку.",
            "ka": "ჯერ არ არის სწორი. ყურადღება მიაქციე მინიშნებას.",
            "en": "Not quite. Use the hint to try again.",
        }[explanation_lang],
        "corrected_version": corrected,
    }
