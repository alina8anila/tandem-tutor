"""Детермінований мок AI: тести й локальна робота без ключа."""

import re
from copy import deepcopy
from difflib import SequenceMatcher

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
    known_words: list[str] | None = None,
    transcript: list[dict] | None = None,
    **_ignored,
) -> dict:
    dictionary = DEMO_WORDS.get(target_lang, {})
    recognized = []
    seen = set()

    def add_word(raw):
        key = normalize_word(raw)
        if not key or key in seen:
            return
        seen.add(key)
        native, transliteration = dictionary.get(key, ("", ""))
        recognized.append(
            {
                "original": raw,
                "word_target": raw,
                "word_native": native,
                "transliteration": transliteration,
            }
        )

    if known_words is not None:
        for raw in known_words:
            text = " ".join(str(raw or "").split())
            if text:
                add_word(text)
    else:
        for raw in _split_words(known_text):
            add_word(raw)

    known_words_out = recognized

    if transcript is not None:
        correct = [probe for probe in transcript if probe.get("correct") is True]
        if sum(probe.get("band", 0) >= 2 for probe in correct) >= 2:
            level = "A2.0"
        elif sum(probe.get("band", 0) >= 1 for probe in correct) >= 2:
            level = "A1.0"
        elif correct:
            level = "A0.5"
        else:
            level = "A0.0"
    else:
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
        "known_words": known_words_out,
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
        "Запитай, що хоче замовити співрозмовник.",
    ],
    "chat_dialogue": [
        {
            "uk": "Що ти хочеш замовити?",
            "ka": "რის შეკვეთა გინდა?",
            "uk_transliteration": "Shcho ty khochesh zamovyty?",
            "ka_transliteration": "Ris shekveta ginda?",
        },
        {
            "uk": "Я хочу каву.",
            "ka": "მე ყავა მინდა.",
            "uk_transliteration": "Ya khochu kavu.",
            "ka_transliteration": "Me qava minda.",
        },
        {
            "uk": "А ти що хочеш?",
            "ka": "შენ რა გინდა?",
            "uk_transliteration": "A ty shcho khochesh?",
            "ka_transliteration": "Shen ra ginda?",
        },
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

CAFE_ADVANCED_WORDS = (
    ("з собою", "წასაღებად", "z soboiu", "tsasaghebad",
     "Хочеш каву з собою?", "ყავა წასაღებად გინდა?",
     "Khochesh kavu z soboiu?", "Qava tsasaghebad ginda?"),
    ("без цукру", "უშაქროდ", "bez tsukru", "ushaqrod",
     "Мені каву без цукру.", "ყავა უშაქროდ მინდა.",
     "Meni kavu bez tsukru.", "Qava ushaqrod minda."),
    ("з вівсяним молоком", "შვრიის რძით", "z vivsianym molokom", "shvriis rdzit",
     "Можна каву з вівсяним молоком?", "შეიძლება ყავა შვრიის რძით?",
     "Mozhna kavu z vivsianym molokom?", "Sheidzleba qava shvriis rdzit?"),
    ("без кофеїну", "უკოფეინო", "bez kofeinu", "ukopeino",
     "У вас є кава без кофеїну?", "უკოფეინო ყავა გაქვთ?",
     "U vas ye kava bez kofeinu?", "Ukopeino qava gaqvt?"),
    ("з корицею", "დარიჩინით", "z korytseiu", "darichinit",
     "Хочу каву з корицею.", "ყავა დარიჩინით მინდა.",
     "Khochu kavu z korytseiu.", "Qava darichinit minda."),
    ("без льоду", "ყინულის გარეშე", "bez lodu", "qinulis gareshe",
     "Можна каву без льоду?", "შეიძლება ყავა ყინულის გარეშე?",
     "Mozhna kavu bez lodu?", "Sheidzleba qava qinulis gareshe?"),
    ("з карамельним сиропом", "კარამელის სიროფით", "z karamelnym syropom", "karamelis siropit",
     "Хочу каву з карамельним сиропом.", "ყავა კარამელის სიროფით მინდა.",
     "Khochu kavu z karamelnym syropom.", "Qava karamelis siropit minda."),
    ("з подвійною порцією еспресо", "ესპრესოს ორმაგი პორციით",
     "z podviinoiu portsiieiu espreso", "espresos ormagi porsiit",
     "Хочу каву з подвійною порцією еспресо.", "ყავა ესპრესოს ორმაგი პორციით მინდა.",
     "Khochu kavu z podviinoiu portsiieiu espreso.", "Qava espresos ormagi porsiit minda."),
)

MOCK_GRAMMAR = {
    "uk": {
        "title": "როგორ შევუკვეთოთ უკრაინულად: «Я хочу» + არსებითი სახელი",
        "explanation": (
            "კაფეში, როცა რაღაცის შეკვეთა გინდა, დაიწყე ფრაზით «Я хочу», რაც ნიშნავს «მე მინდა». "
            "ამის შემდეგ დაასახელე სასმელი ან კერძი. "
            "უკრაინულში ამ ადგილას ბევრ მდედრობით არსებით სახელს დაბოლოება ეცვლება: «кава» ხდება «каву», ხოლო «вода» — «воду». "
            "ზოგი სიტყვა, მაგალითად «меню», ფორმას ინარჩუნებს. "
            "თავაზიანი თხოვნისთვის ფრაზის ბოლოს დაამატე «будь ласка» და გამოყავი მძიმით. "
            "ჯერ თქვი «Я хочу», შემდეგ დაამატე «каву» და ბოლოს, თუ გინდა, თქვი «будь ласка». "
            "თუ ყავის ნაცვლად წყალი გინდა, იმავე წინადადებაში მხოლოდ «каву» შეცვალე «воду»-თი. "
            "შეამოწმე, რომ ახალი სასმელის ფორმა აირჩიე და წინადადების დანარჩენი ნაწილები შეინარჩუნე."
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
            "Наприкінці можна додати «გთხოვთ», щоб зробити прохання ввічливішим. "
            "Щоб замовити каву, склади разом «მე მინდა» і «ყავა», а тоді прочитай готову репліку вголос. "
            "Якщо передумала й хочеш воду, підстав «წყალი» замість «ყავა». "
            "Перевір, чи в репліці є форма «მინდა» та назва саме того напою, який хочеш замовити."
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
            "prompt": "კაფეში პარტნიორი გეკითხება, რას დალევ. უპასუხე უკრაინულად: «მე მინდა ყავა.»",
            "hint": "დაიწყე «Я хочу»-თი და დააკვირდი სასმელის სახელის დაბოლოებას.",
            "accepted_answers": ["я хочу каву", "хочу каву", "я хочу каву будь ласка"],
            "explanation": "დაიწყე სიტყვებით «Я хочу» და შემდეგ დაასახელე სასმელი. «хочу»-ს შემდეგ «кава» იცვლის დაბოლოებას და იწერება «каву».",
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
            "prompt": "Ви з партнером обираєте напої в кафе. Відповідай грузинською: «Я хочу каву.»",
            "hint": "Почни з моделі «я хочу», а назву напою візьми зі словника.",
            "accepted_answers": ["მე მინდა ყავა", "მინდა ყავა", "მე მინდა ყავა გთხოვთ"],
            "explanation": "Почни з «მე მინდა», щоб сказати «я хочу». Потім назви напій «ყავა», який у цій репліці зберігає словникову форму.",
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
        "text_target": "Я хочу каву, будь ласка. А ти?",
        "text_native": "მე ყავა მინდა, გთხოვ. შენ კი?",
        "scenario": "შეუთანხმდი პარტნიორს, რას შეუკვეთავთ კაფეში.",
        "hint": "შეგიძლია სხვა სასმელი აირჩიო.",
    },
    "ka": {
        "text_target": "მე ყავა მინდა, გთხოვ. შენ კი?",
        "text_native": "Я хочу каву, будь ласка. А ти?",
        "scenario": "Домовся з партнером, що замовите в кафе.",
        "hint": "Можеш назвати інший напій.",
    },
}


def generate_theme(*, topic_requests=(), **_ignored) -> dict:
    theme = deepcopy(MOCK_THEME)
    used = next((request["rank"] for request in topic_requests if any(
        word in request["topic"].lower() for word in ("кафе", "კაფე", "café", "coffee")
    )), 0)
    theme["used_request"] = used
    theme["declined_requests"] = list(range(1, used or len(topic_requests) + 1))
    return theme


def generate_user_lesson(
    *, target_lang: str, word_count: int = 4, cefr_level: str = "A0.0",
    known_words=(), script_literacy="none", advanced_chat=False, **_ignored,
) -> dict:
    is_uk = target_lang == "uk"
    known_keys = set(map(normalize_word, known_words))
    word_pool = CAFE_ADVANCED_WORDS if advanced_chat else CAFE_WORDS

    words = []
    chat_turns = []
    for uk, ka, uk_latin, ka_latin, example_uk, example_ka, roman_uk, roman_ka in word_pool:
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
        if advanced_chat and len(chat_turns) < 3:
            chat_turns.append({
                "target": words[-1]["example_target"],
                "native": words[-1]["example_native"],
                "transliteration": roman_uk if is_uk else roman_ka,
                "vocab_ref": target,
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
    if advanced_chat and words:
        card = words[0]
        word = next(word for word in word_pool if word[0 if is_uk else 1] == card["target"])
        _, _, uk_latin, ka_latin, *_ = word
        for drill in drills:
            drill["vocab_refs"] = [card["target"]]
        drills[0].update({
            "prompt": f"თარგმნე უკრაინულად: «{card['example_native']}»" if is_uk
            else f"Переклади грузинською: «{card['example_native']}»",
            "hint": "გაიხსენე, რა დეტალი უნდა დაამატო შეკვეთას." if is_uk
            else "Згадай, яку деталь треба додати до замовлення.",
            "explanation": "გამოიყენე ახალი ფრაზა შეკვეთის დასაზუსტებლად." if is_uk
            else "Уточни замовлення новою фразою з картки.",
            "accepted_answers": [card["example_target"], card["example_target"].rstrip(".?")],
            "accepted_transliterations": [chat_turns[0]["transliteration"]],
        })
        drills[1].update({
            "prompt": (
                'შეავსე გამოტოვებული ადგილი შეკვეთის დეტალით: '
                if is_uk else "Заповни пропуск деталлю замовлення: "
            ) + f"«{card['example_target'].replace(card['target'], '___')}»",
            "hint": f"რას ნიშნავს «{card['native']}»?" if is_uk else f"Як сказати «{card['native']}»?",
            "explanation": "ახალი ფრაზა შეკვეთის დეტალს აღწერს." if is_uk
            else "Ця фраза описує деталь замовлення.",
            "accepted_answers": [card["target"], card["target"] + "."],
            "accepted_transliterations": [card["transliteration"]],
            "transliteration": card["example_transliteration"].replace(card["transliteration"], "___"),
        })
        drills[2].update({
            "prompt": f"თარგმნე ქართულად: «{card['target']}»" if is_uk
            else f"Переклади українською: «{card['target']}»",
            "hint": "გაიხსენე ახალი ფრაზის მნიშვნელობა." if is_uk else "Згадай значення нової фрази.",
            "explanation": f"ამ ფრაზის თარგმანია «{card['native']}»." if is_uk
            else f"Ця фраза означає «{card['native']}».",
            "accepted_answers": [card["native"], card["native"] + "."],
            "accepted_transliterations": [ka_latin if is_uk else uk_latin],
            "transliteration": card["transliteration"] if script_literacy == "none" else "",
        })
    return {
        "topic_target": MOCK_THEME[f"topic_{target_lang}"],
        "topic_native": MOCK_THEME["topic_ka" if is_uk else "topic_uk"],
        "goal": "შეუკვეთე სასმელი კაფეში." if is_uk else "Замовити напій у кафе.",
        "grammar": grammar,
        "vocabulary": words,
        "drills": drills,
        "chat_turns": chat_turns,
        "live_mission": dict(MOCK_MISSIONS[target_lang]),
        "estimated_minutes": 8,
        "cefr_level": cefr_level,
    }


_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
NEGATIONS = frozenset({"не", "ні", "немає", "no", "not", "dont", "don't", "არ", "არა"})


def _tokens(text: str) -> list[str]:
    return _WORD_RE.findall((text or "").lower())


def _mock_matches(answer: str, accepted_answers: list[str]) -> bool:
    """Наближений локальний збіг для мок-режиму.

    Мок не має Gemini, тож зараховуємо відповідь, якщо послідовність слів
    збігається майже повністю. Це прибирає хибні «неправильно» на кшталт
    «та» замість «й», але не пропускає зміну заперечення чи інший зміст.
    """
    answer_tokens = _tokens(answer)
    if not answer_tokens:
        return False
    answer_negated = any(token in NEGATIONS for token in answer_tokens)
    for accepted in accepted_answers:
        accepted_tokens = _tokens(accepted)
        if not accepted_tokens:
            continue
        if answer_tokens == accepted_tokens:
            return True
        if answer_negated != any(token in NEGATIONS for token in accepted_tokens):
            continue
        if SequenceMatcher(None, answer_tokens, accepted_tokens).ratio() >= 0.7:
            return True
    return False


def evaluate_drill(
    *,
    accepted_answers: list[str],
    answer: str = "",
    explanation_lang: str = "en",
    **_ignored,
) -> dict:
    corrected = (accepted_answers or [""])[0]
    if _mock_matches(answer, accepted_answers or []):
        return {
            "is_correct": True,
            "feedback": {
                "uk": "Правильно!",
                "ka": "სწორია!",
                "en": "Correct!",
            }[explanation_lang],
            "corrected_version": "",
        }
    return {
        "is_correct": False,
        "feedback": {
            "uk": "Поки що не те. Зверни увагу на підказку.",
            "ka": "ჯერ არ არის სწორი. ყურადღება მიაქციე მინიშნებას.",
            "en": "Not quite. Use the hint to try again.",
        }[explanation_lang],
        "corrected_version": corrected,
    }
