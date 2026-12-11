"""Статичні тексти й банк фраз для калібрування.

Використовуються, коли Gemini недоступний, а також у мок-режимі.
"""

from tutor.services.languages import teaching_language

STEP_FIELDS = {1: 1, 2: 2, 3: 1}

CALIBRATION_COPY = {
    "uk": {
        "adaptive_focus": {"A0": "Базові слова та короткі фрази", "A1": "Прості запитання й відповіді про повсякденне життя", "A2": "Короткі повідомлення про плани й минулі події"},
        "adaptive_topic": {"A0": "Знайомство та вітання", "A1": "Мій день", "A2": "Плани на вихідні"},
        "intro": "Це не іспит. Можна помилятися або пропустити будь-який крок.",
        "step": "Крок",
        "read_prompt": "Переклади речення рідною мовою.",
        "write_prompt": "Переклади подане речення мовою, яку вивчаєш.",
        "topics_prompt": "Напиши теми, які хочеш вивчати. Можна кілька — через кому або з нового рядка.",
        "words_prompt": "Напиши слова, фрази чи вітання, які вже знаєш мовою навчання. Можна латиницею або кирилицею.",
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
        "adaptive_focus": {"A0": "ძირითადი სიტყვები და მოკლე ფრაზები", "A1": "მარტივი კითხვები და პასუხები ყოველდღიურ ცხოვრებაზე", "A2": "მოკლე შეტყობინებები გეგმებსა და წარსულ მოვლენებზე"},
        "adaptive_topic": {"A0": "გაცნობა და მისალმება", "A1": "ჩემი დღე", "A2": "შაბათ-კვირის გეგმები"},
        "intro": "ეს გამოცდა არ არის. შეცდომები დასაშვებია და შეგიძლია ნებისმიერი ნაბიჯი გამოტოვო.",
        "step": "ნაბიჯი",
        "read_prompt": "თარგმნე წინადადება შენს მშობლიურ ენაზე.",
        "write_prompt": "მოცემული წინადადება თარგმნე ენაზე, რომელსაც სწავლობ.",
        "topics_prompt": "დაწერე თემები, რომელთა სწავლაც გინდა. შეიძლება რამდენიმე — მძიმით ან ახალი ხაზით.",
        "words_prompt": "დაწერე სიტყვები, ფრაზები ან მისალმებები, რომლებიც შესასწავლ ენაზე უკვე იცი. შეიძლება ლათინურით ან კირილიცით.",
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
        "adaptive_focus": {"A0": "Basic words and short phrases", "A1": "Simple questions and answers about daily life", "A2": "Short messages about plans and past events"},
        "adaptive_topic": {"A0": "Introductions and greetings", "A1": "My day", "A2": "Weekend plans"},
        "intro": "This is a placement check. Mistakes are fine, and you can skip any step.",
        "step": "Step",
        "read_prompt": "Translate the sentence into your native language.",
        "write_prompt": "Translate the sentence below into the language you’re learning.",
        "topics_prompt": "Write the topics you want to learn. You can add several, separated by commas or line breaks.",
        "words_prompt": "Write words, phrases or greetings you already know in the language you’re learning. Latin or Cyrillic is fine.",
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


# Each pair expresses the same meaning in Ukrainian and Georgian.
# The target-language script is supplied for reading, and the other
# language for writing. Answers stay on the server.
ADAPTIVE_PHRASES = (
    (
        ("Як справи?", "როგორ ხარ?", "rogor khar?", "yak spravy?"),
        ("Я хочу води.", "წყალი მინდა.", "tsqali minda.", "ya khochu vody."),
        ("Це мій дім.", "ეს ჩემი სახლია.", "es chemi sakhlia.", "tse mii dim."),
        ("Де кафе?", "სად არის კაფე?", "sad aris kafe?", "de kafe?"),
        ("Я вдома.", "მე სახლში ვარ.", "me sakhlshi var.", "ya vdoma."),
    ),
    (
        (
            "Я живу в Тбілісі й працюю в кафе.",
            "მე თბილისში ვცხოვრობ და კაფეში ვმუშაობ.",
            "me tbilisshi vtskhovrob da kafeshi vmushaob.",
            "ya zhyvu v tbilisi i pratsiuiu v kafe.",
        ),
        (
            "Завтра вранці я йду на роботу.",
            "ხვალ დილით სამსახურში მივდივარ.",
            "khval dilit samsakhurshi mivdivar.",
            "zavtra vrantsi ya idu na robotu.",
        ),
        (
            "О котрій годині відчиняється магазин?",
            "რომელ საათზე იხსნება მაღაზია?",
            "romel saatze ikhsneba maghazia?",
            "o kotrii hodyni vidchyniaietsia mahazyn?",
        ),
        (
            "Моя сестра любить чай, а я люблю каву.",
            "ჩემს დას ჩაი უყვარს, მე კი ყავა მიყვარს.",
            "chems das chai uqvars, me ki qava miqvars.",
            "moia sestra liubyt chai, a ya liubliu kavu.",
        ),
        (
            "Автобусна зупинка біля банку.",
            "ავტობუსის გაჩერება ბანკთან არის.",
            "avtobusis gachereba banktan aris.",
            "avtobusna zupynka bilia banku.",
        ),
    ),
    (
        (
            "Поїзд відправляється о шостій, тому нам треба прийти на вокзал раніше.",
            "მატარებელი ექვს საათზე გადის, ამიტომ სადგურზე ადრე უნდა მივიდეთ.",
            "matarebeli ekvs saatze gadis, amitom sadgurze adre unda mividet.",
            "poizd vidpravliaietsia o shostii, tomu nam treba pryity na vokzal ranishe.",
        ),
        (
            "Учора мені не вдалося піти до магазину, тому сьогодні я куплю хліб.",
            "გუშინ მაღაზიაში ვერ წავედი, ამიტომ პურს დღეს ვიყიდი.",
            "gushin maghaziashi ver tsavedi, amitom purs dghes viqidi.",
            "uchora meni ne vdalosia pity do mahazynu, tomu siohodni ya kupliu khlib.",
        ),
        (
            "Якщо завтра буде гарна погода, зустрінемося біля парку після роботи.",
            "თუ ხვალ კარგი ამინდი იქნება, სამსახურის შემდეგ პარკთან შევხვდეთ.",
            "tu khval kargi amindi ikneba, samsakhuris shemdeg parktan shevkhvdet.",
            "iakshcho zavtra bude harna pohoda, zustrinemosia bilia parku pislia roboty.",
        ),
        (
            "Я замовляю суп, бо він дешевший за салат і вже готовий.",
            "წვნიანს ვუკვეთავ, რადგან სალათზე იაფია და უკვე მზად არის.",
            "tsvnians vukvetav, radgan salatze iapia da ukve mzad aris.",
            "ya zamovliaiu sup, bo vin deshevshyi za salat i vzhe hotovyi.",
        ),
        (
            "Зараз аптека зачинена, але можна купити ліки біля вокзалу.",
            "ახლა აფთიაქი დაკეტილია, მაგრამ წამლის ყიდვა სადგურთან შეიძლება.",
            "akhla aptiaki daketilia, magram tsamlis qidva sadgurtan sheidzleba.",
            "zaraz apteka zachynena, ale mozhna kupyty liky bilia vokzalu.",
        ),
    ),
)


def adaptive_phrase(target_lang, band, index, direction):
    ukrainian, georgian, georgian_latin, ukrainian_latin = ADAPTIVE_PHRASES[band][index]
    if target_lang == "uk":
        target, native = ukrainian, georgian
        target_latin, native_latin = ukrainian_latin, georgian_latin
    else:
        target, native = georgian, ukrainian
        target_latin, native_latin = georgian_latin, ukrainian_latin

    if direction == "translate_to_native":
        return {"text": target, "translation": native, "transliteration": target_latin,
                "answer_transliteration": native_latin}
    return {"text": native, "translation": target, "answer_transliteration": target_latin}
