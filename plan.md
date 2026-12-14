# Технічне завдання (Project Blueprint): Tandem Tutor — Contextual Tandem Language Tutor (Django + DRF + JWT) — v2.1

## 1. Історія та мета проєкту (контекст)

У мене є хлопець з Грузії, і ми хочемо вивчити мови одне одного (я вчу грузинську, він — українську). Жорсткого дедлайну немає. Головна мета: вчити мови у власному темпі, системно, ефективно та з живим застосуванням у щоденному спілкуванні.

**Стек:** Django 5 + Django REST Framework (я добре знаю цей стек).

**Суть продукту:** мінімалістичний mobile-first веб-додаток, який встановлюється на телефон як застосунок (PWA). Весь навчальний контент, калібрування, перевірка вправ і розбір фраз генеруються через Gemini API зі Structured Outputs (JSON Schema).

**Головна механіка (синхронізація):** ШІ генерує спільну мікро-тему для нас двох (з урахуванням поточного рівня кожного та вже вивченого словника), дає короткий інтерактивний тренажер на 5–10 хвилин, а після того як обоє пройшли вправи — відкриває спільну «секретну місію»: конкретне завдання, що написати або сказати одне одному в реальному месенджері. Прогрес не прив'язаний до штучних тижнів — складність росте адаптивно.

## 2. Сценарій користувача

### 2.1 Реєстрація (мова визначається тут)

Поля:

- `username`, `password` (валідатори Django), `display_name` (необов'язково);
- `target_lang` — **яку мову вчу**: `ka` (грузинська) або `uk` (українська);
- `invite_code` — необов'язково;
- `native_lang` **не запитуємо** — виводиться автоматично як протилежна мова;
- `explanation_lang` — поле сумісності API. Інтерфейс і пояснення використовують `native_lang`; до визначення рідної мови — англійська.

Логіка:

- Без `invite_code` створюється нова `Room`: `invite_code` генерується сервером (8 символів, без неоднозначних `0/O/1/I`), `lang_a = target_lang`, `lang_b = native_lang`.
- З `invite_code`: сервер **ігнорує** надісланий `target_lang` і ставить `target_lang = native_lang партнера` (і навпаки). Усе — в транзакції з `select_for_update()` на `Room`, щоб третій учасник не проскочив.
- Після реєстрації `onboarding_state = "survey"`.

### 2.2 Анкета при першому вході (1 тап, без ШІ)

Мову вже знаємо з реєстрації, тому питаємо **лише одне**:

- «Чи вмієш читати абетку?» — `Так, вільно` / `Трохи` / `Взагалі ні`.

Зберігається в `User.script_literacy`. Це критичний прапорець для промптів:

- `fluent` → транскрипція лише для нових/складних слів;
- `some` → транскрипція для всіх нових слів, поступово зникає після 3 правильних повторень;
- `none` → транскрипція всюди + перший урок — знайомство з абеткою; у вправах дозволено вводити латиницею.

Анкета й калібрування відкриваються рідною мовою, визначеною під час реєстрації.

### 2.3 Міні-діалог з ШІ (Calibration Chat)

Коротка перевірка читання й письма рідною мовою учня. Кожен крок можна пропустити.

**Крок 1.** Учень за бажанням записує відомі слова, фрази й вітання мовою навчання. Вони можуть поповнити словник.

**Кроки 2–6.** Застосунок показує одне завдання за раз: перекласти фразу або написати її мовою навчання. Перше завдання базове (A0). Правильна відповідь підвищує складність на один рівень, помилка знижує, пропуск зберігає поточну. Найскладніші завдання перевіряють A2.

Сесія живе в БД (`CalibrationSession`), тому можна закрити застосунок і повернутися. Обмеження відповіді — 2000 символів.

**Вихід калібрування (JSON у базу):**

```json
{
  "cefr_level": "A1.0",
  "script_literacy": "fluent",
  "known_words": [
    {
      "word_target": "გამარჯობა",
      "word_native": "привіт",
      "transliteration": "gamarjoba"
    }
  ],
  "starting_focus": "Базові дієслова стану та займенники в теперішньому часі",
  "recommended_topic": "Знайомство та вітання",
  "placement_notes": "Читає вільно, знає вітання, але плутає порядок слів у питаннях."
}
```

Правила обробки:

- Нове калібрування дає орієнтовний стартовий рівень `A0.0`, `A0.5`, `A1.0` або `A2.0`. Для A1 чи A2 потрібна правильна відповідь на читання і на письмо відповідної або вищої складності. Попередній формат зберігається для сесій, у яких учень уже відповідав.
- `script_literacy` — **не вгадується з тексту**. Повертається підтверджене значення з анкети. Якщо ШІ бачить суперечність (наприклад, людина з «вільно» писала тільки латиницею), UI пропонує змінити налаштування, але автоматично не змінює.
- `known_words` → рядки `Vocabulary` зі `status='known'`, `source='calibration'`. Дедуплікація за нормалізованим ключем. Система не змушує вчити «Гамарджоба» по третьому колу; але якщо людина помиляється на цьому слові у вправі — воно стає `learning`.
- `starting_focus`, `recommended_topic` → `User` і перший урок.
- Усе зберігається транзакційно, `User.is_calibrated = True`.
- Повторне калібрування доступне з налаштувань: перезаписує рівень/focus, але **не видаляє** історію уроків. Слова, які вже `learning`/`learned`, не перезаписуються.

**Екран результату:** мій рівень (наприклад, `A0.2`), скільки слів уже знаю, стартовий фокус, рекомендована тема, кнопка «Перший урок». Якщо партнера ще немає — кнопка «Запросити партнера». Спільний урок доступний після калібрування обох.

### 2.4 Щоденний цикл

1. Відкриваю застосунок → бачу картку уроку дня: тема, скільки хвилин, статус партнера.
2. Проходжу: граматична модель → 4–5 слів → 3 вправи.
3. Позначаю «Я готовий». **Хто зробив це першим — той обирає тему наступного уроку** (див. 4.9). Коли обидва готові — відкривається «Секретна місія».
4. Обидва виконують місію в реальному месенджері й підтверджують це в застосунку. Якщо партнер не підтвердив — **чекаємо** (є кнопка «Нагадати партнеру»); жодних авто-завершень.
5. Коли обидва підтвердили: урок завершується, стрік +1, слова оновлюють статус, рівень коригується, наступний урок бере тему переможця.

> **Про стрік.** Він рахується за датою завершення уроку, коли обидва підтвердили місію. Кілька завершених уроків за один день дають один день стріка. Після пропущеного дня нове завершення починає стрік з одного дня.

### 2.5 SOS-перекладач

Вставляю фразу з месенджера → отримую переклад, послівний розбір із підсвіткою відомих/нових слів, граматичне пояснення мовою пояснень і готову відповідь. Нові слова можна одним тапом додати в словник.

## 3. Технологічний стек

- **Backend:** Python 3.11+, Django 5.x, DRF, `django-cors-headers` (тільки для dev), `whitenoise` (статика), `gunicorn`.
- **Auth:** JWT через `djangorestframework-simplejwt` (два окремі акаунти).
- **DB:** PostgreSQL на Neon через `dj-database-url`; драйвер `psycopg[binary]` (не `psycopg2-binary`).
- **AI:** офіційний SDK `google-genai`, `types.GenerateContentConfig` з `response_schema` / `response_mime_type="application/json"`. Модель — з env (`GEMINI_MODEL`), не хардкод.
- **Frontend:** SPA на vanilla ES modules + самописний CSS (CSS custom properties, dark mode). **Без CDN**: Tailwind CDN не працює офлайн і не призначений для продакшену; шрифти й JS — локальні файли. Роздається тим самим Django (same-origin → CORS і два деплої не потрібні).
- **PWA:** `manifest.webmanifest` + service worker + іконки + `offline.html`.
- **Dev-інструменти:** `pytest`, `pytest-django`, `factory_boy`, `ruff`, `django-environ`.

## 4. Архітектура бази даних (Django Models)

Ключове рішення: **ніяких паралельних `user1/user2`**. Пара описується кімнатою, а прогрес кожного — окремим рядком учасника уроку.

### 4.1 `Room` — спільна кімната пари

```python
id: UUIDField(default=uuid.uuid4, primary_key=True)
invite_code: CharField(max_length=8, unique=True, db_index=True)
lang_a: CharField(max_length=5)          # перша мова пари (uk/ka)
lang_b: CharField(max_length=5)          # друга мова пари
streak_days: PositiveIntegerField(default=0)
last_streak_date: DateField(null=True)   # без цього стрік не скидається
created_at: DateTimeField(auto_now_add=True)
```

- Інвайт валідний, поки в кімнаті < 2 учасників. Після заповнення — деактивується.
- `POST /api/v1/room/rotate-invite/` — змінити код, якщо він «засвітився» (до приєднання партнера).
- Приєднання — тільки в транзакції: `Room.objects.select_for_update().get(invite_code=...)`, перевірка кількості учасників.

### 4.2 `User(AbstractUser)`

```python
display_name: CharField(max_length=50, blank=True)
room: ForeignKey(Room, null=True, on_delete=SET_NULL, related_name="members")
native_lang: CharField(max_length=5)          # виводиться з target, не з клієнта
target_lang: CharField(max_length=5)          # обрано на реєстрації
explanation_lang: CharField(max_length=5, default="en")  # поле сумісності API
script_literacy: CharField(max_length=10, default="none") # fluent | some | none
cefr_level: CharField(max_length=6, default="A0.0")       # валідація A0.0–C1.9
level_updated_at: DateTimeField(null=True)
starting_focus: TextField(blank=True)
recommended_topic: CharField(max_length=200, blank=True)
is_calibrated: BooleanField(default=False)
survey_completed_at: DateTimeField(null=True)
```

- `AUTH_USER_MODEL = "accounts.User"` **до першої міграції**.
- `native_lang = "uk" if target_lang == "ka" else "ka"`; узгоджується з мовами кімнати.
- Рівень оновлюється після кожного завершеного уроку (див. 4.8).

### 4.3 `CalibrationSession`

```python
id: UUIDField(primary_key=True)
user: ForeignKey(User, on_delete=CASCADE, related_name="calibrations")
status: CharField(choices=["in_progress", "completed", "failed"])
step: PositiveSmallIntegerField(default=1)      # 1..3
answers: JSONField(default=list)                # [{step, question, answer}]
result: JSONField(null=True)                    # фінальний профіль
ai_model: CharField(max_length=50, blank=True)
prompt_version: CharField(max_length=20, blank=True)
created_at / completed_at: DateTimeField(...)
```

Одна активна сесія на користувача (partial unique index при потребі). Дозволяє перервати й продовжити.

### 4.4 `Vocabulary` — індивідуальний словник

```python
user: ForeignKey(User, on_delete=CASCADE, related_name="vocabulary")
word_target: CharField(max_length=200)       # грузинською/українською
word_key: CharField(max_length=200, db_index=True)  # нормалізований ключ
word_native: CharField(max_length=200)
transliteration: CharField(max_length=200, blank=True)
status: CharField(default="learning")        # known | learning | learned
source: CharField(default="lesson")          # calibration | lesson | sos | manual
source_lesson: ForeignKey(Lesson, null=True, on_delete=SET_NULL)
times_practiced: PositiveIntegerField(default=0)
times_correct: PositiveIntegerField(default=0)
last_practiced: DateTimeField(null=True)
next_review_at: DateTimeField(null=True)
interval_days: PositiveIntegerField(default=0)
ease: FloatField(default=2.5)
created_at: DateTimeField(auto_now_add=True)
```

- `UniqueConstraint(fields=["user", "word_key"])`; `word_key = normalize(word_target)` (trim, lowercase, прибрати пунктуацію/подвійні пробіли) — оновлюється в `save()`.
- `status`: `known` — знав до калібрування, за замовчуванням не тренуємо; `learning` — активне; `learned` — засвоєне (інтервал ≥ 21 дня і ≥ 3 правильні відповіді).
- `last_practiced` — **не `auto_now`**, а явне оновлення під час відповіді (інакше ламає SRS).
- Розклад флешкарток через FSRS-6 із цільовим запам’ятовуванням 90%. Після перевороту картки показуємо чотири оцінки (`again`, `hard`, `good`, `easy`) з інтервалами. Початкові кроки — 1 і 10 хвилин, повторне навчання — 10 хвилин. Денний ліміт — 20 різних карток, короткі повторення вже оцінених карток у цей ліміт не входять.
- Якщо доступні картки закінчилися, показуємо наступну картку на короткому кроці навчання достроково, коли до неї лишилося до 20 хвилин.

### 4.5 `Lesson` — спільний урок пари

```python
id: UUIDField(primary_key=True)
room: ForeignKey(Room, on_delete=CASCADE, related_name="lessons")
topic: CharField(max_length=200)
status: CharField(default="generating")
    # generating | ready | active | completed | failed | abandoned
ai_model: CharField(max_length=50, blank=True)
prompt_version: CharField(max_length=20, blank=True)
schema_version: CharField(max_length=10, default="2")
error_code: CharField(max_length=40, blank=True)   # для дебагу, не для клієнта
created_at / ready_at / completed_at: DateTimeField(...)
```

- `UniqueConstraint(fields=["room"], condition=Q(status__in=["generating","ready","active"]), name="one_active_lesson_per_room")` — один активний урок на кімнату (Postgres partial unique index). Подвійний тап не створює два уроки й не палить квоту.
- Ліниве прибирання (під час наступного `GET /lessons/current/` чи `POST /generate/`, без cron на безкоштовному хостингу):
  - `generating` > 3 хв → `failed`;
  - `ready`/`active`, який **ніхто не почав** (0 `DrillAttempt`) і минуло > 7 днів → `abandoned` (без стріка);
  - якщо хоч один учасник уже почав або натиснув «Я готовий» — урок **не завершується автоматично**, кімната чекає підтвердження партнера (свідоме рішення).

### 4.6 `LessonParticipant` — прогрес кожного в уроці

```python
lesson: ForeignKey(Lesson, on_delete=CASCADE, related_name="participants")
user: ForeignKey(User, on_delete=CASCADE, related_name="lesson_parts")
lesson_json: JSONField()                 # повний AI-вихід (з відповідями!)
is_ready: BooleanField(default=False)
ready_at: DateTimeField(null=True)
is_completed: BooleanField(default=False)  # підтвердив місію
completed_at: DateTimeField(null=True)
level_before: CharField(max_length=6)    # для історії прогресу
created_at: DateTimeField(auto_now_add=True)
```

- `UniqueConstraint(fields=["lesson", "user"])`.
- **`lesson_json` зберігає правильні відповіді, але серіалайзер для клієнта їх вирізає.** На клієнт віддаємо лише `prompt`, `hint`, `type`, `id`.
- `ready_at` — не лише позначка: **найраніший `ready_at` визначає, хто обирає тему наступного уроку** (див. 4.9).

### 4.7 `DrillAttempt` — спроби відповідей

```python
participant: ForeignKey(LessonParticipant, on_delete=CASCADE, related_name="attempts")
drill_id: CharField(max_length=16)
answer: TextField()
is_correct: BooleanField()
feedback: TextField(blank=True)
checked_by: CharField(choices=["local", "ai"])   # чим перевірено
created_at: DateTimeField(auto_now_add=True)
```

- Дає резюме після перезавантаження, історію для адаптації рівня й аналітику.
- Індекс `(participant, created_at)`.

### 4.8 Рівень CEFR (адаптивність)

- Шкала: `A0.0` … `C1.9` з кроком 0.1 (`A0.0–A0.9` = абсолютний початок і алфавіт).
- Стартовий рівень визначає калібрування. Новий формат перевіряє рівні від A0 до A2.
- Після кожного завершеного уроку: точність останніх 20 **перших** спроб (ретраї не рахуються, щоб не накрутити рівень) —
  - **підвищення `+0.1`**: точність ≥ 90%, ≥ 20 спроб і кожен із двох останніх уроків ≥ 80%;
  - **зниження `−0.1`**: точність < 50%;
  - інакше без змін.
- Максимум **±0.1 за урок** (свідомо повільно: `A0.2 → A1.0` — приблизно 8–12 уроків), клемп `A0.0`–`C1.9`, `level_updated_at = now`.
- Перші 2 уроки після калібрування — період стабілізації, без підвищення.
- Рівень впливає на довжину речень, кількість нових слів (A0–A1: 3–4, A2: 5, B1+: 6–8) і граматичні моделі.

### 4.9 `LessonRequest` — тема наступного уроку за побажанням

```python
room: ForeignKey(Room, on_delete=CASCADE, related_name="lesson_requests")
user: ForeignKey(User, on_delete=CASCADE, related_name="lesson_requests")
prompt: CharField(max_length=120)
status: CharField(default="pending")     # pending | used | discarded
lesson: ForeignKey(Lesson, null=True, on_delete=SET_NULL)
created_at: DateTimeField(auto_now_add=True)
```

- Один `pending` на користувача в кімнаті: нове побажання замінює старе (старе → `discarded`).
- Побажання **не викликає ШІ** — це просто збережений текст. Виклик відбувається лише під час наступної генерації уроку (економія квоти).
- **Хто обирає тему:** той, хто першим натиснув «Я готовий» у поточному уроці — найраніший `LessonParticipant.ready_at`. Критерій — саме `ready_at`, а не підтвердження місії: людина вже закінчила тренажер, не треба чекати месенджер. Нічия за `ready_at` — пріоритет у того, хто раніше створив побажання.
- Пріоритет під час генерації: побажання переможця → побажання партнера → стандартна тема.
- Невикористане побажання **не згорає**: лишається `pending` і може зіграти наступного разу.
- Якщо ШІ відкинув побажання (небезпека, безглуздя, неможливо вписати в рівень) — `discarded`, fallback на побажання партнера, потім на стандартну тему. Користувач бачить делікатне пояснення.
- Побажання партнера **видиме** в UI як підказка («Гіоргі хоче: басейн»), але рішення за переможцем.

## 5. API (DRF, версія `/api/v1/`)

Формат помилок — стандартний DRF `{"detail": "..."}` / `{"field": ["..."]}`. Пагінація списків — `?page=`. Усі AI-ендпоінти мають окремий throttle.

### 5.1 Авторизація та профіль

| Метод | Шлях | Призначення |
|---|---|---|
| POST | `/api/v1/auth/register/` | `{username, password, display_name?, target_lang?, invite_code?}` → JWT + профіль. Без коду потрібна мова навчання, щоб створити нову кімнату. За валідним кодом користувач приєднується до кімнати. |
| POST | `/api/v1/auth/login/` | JWT-логін (throttle 5/хв) |
| POST | `/api/v1/auth/refresh/` | Оновлення access (rotation) |
| POST | `/api/v1/auth/logout/` | Blacklist refresh-токена |
| GET | `/api/v1/me/` | **Bootstrap**: профіль, партнер, кімната, інвайт, стрік, поточний урок, лічильники (due-слова), onboarding-прапорці |
| PATCH | `/api/v1/me/` | `display_name`, `explanation_lang`, `script_literacy` (зміна алфавітного прапорця) |
| GET | `/api/v1/me/export/` | JSON-експорт усіх даних |
| DELETE | `/api/v1/me/` | Видалення акаунта (з підтвердженням пароля) |

JWT: access 15 хв, refresh 30 днів, `ROTATE_REFRESH_TOKENS=True`, `BLACKLIST_AFTER_ROTATION=True` (потрібен `token_blacklist`).

### 5.2 Кімната

- `GET /api/v1/room/` — учасники, мови, стрік, інвайт (видно тільки своїм).
- `POST /api/v1/room/rotate-invite/` — новий код, поки кімната не заповнена.

### 5.3 Онбординг і калібрування

- `POST /api/v1/onboarding/survey/` — `{script_literacy: "fluent"|"some"|"none"}`. Мову інтерфейсу й пояснень беруть із профілю.
- `POST /api/v1/calibration/start/` — створює `CalibrationSession`, повертає інтро + крок 1.
- `POST /api/v1/calibration/{id}/answer/` — `{answer: "..."}` → наступний крок або фінальний профіль (на 3-му кроці).
- `GET /api/v1/calibration/{id}/` — стан (для відновлення після закриття).
- `POST /api/v1/calibration/{id}/restart/` — почати заново.

### 5.4 Уроки та тренажер

- `POST /api/v1/lessons/generate/` — ідемпотентно: якщо є активний урок — `200` з ним; інакше генерує новий (`201`). Потрібні два відкалібровані учасники. Сервер повертає `409 partner_required` без партнера або `409 partner_not_calibrated` до його калібрування. Враховує `LessonRequest` (див. 4.9).
- `GET /api/v1/lessons/current/` — урок дня для мене: тема, граматика, слова, вправи **без правильних відповідей**, статус партнера, чи розблокована місія, `theme_chooser` (хто обирає тему наступного уроку), побажання обох.
- `GET /api/v1/lessons/{id}/` — те саме для конкретного уроку (тільки своєї кімнати).
- `POST /api/v1/lessons/{id}/drills/{drill_id}/answer/` — `{answer: "..."}` → `{is_correct, feedback, corrected_version, checked_by}` + запис `DrillAttempt`. **Обов'язково `drill_id`**, інакше сервер не знає, з чим порівнювати.
- `POST /api/v1/lessons/{id}/ready/` — позначає мене готовим (фіксує `ready_at`); повертає `{me_ready, partner_ready, mission_unlocked, theme_chooser}`. Якщо я перший — `theme_chooser.is_me = true`, і UI пропонує обрати тему наступного уроку.
- `POST /api/v1/lessons/{id}/mission/confirm/` — я виконав місію. Стани: `waiting_partner_ready` → `mission_unlocked` → `waiting_partner_confirm` → `completed`. **Немає автозавершення за таймером**: поки партнер не підтвердив — чекаємо (кнопка «Нагадати партнеру» — це share на клієнті, окремого ендпоінта не треба). Коли обидва підтвердили → урок `completed`, стрік +1, слова оновлюються, рівень коригується (усе в одній транзакції).
- `GET /api/v1/lessons/history/?page=` — минулі уроки для екрана прогресу й щоб ШІ не повторював теми.

### 5.5 Словник і повторення

- `GET /api/v1/vocabulary/?status=&due=1` — список/фільтр.
- `POST /api/v1/vocabulary/` — додати вручну або з SOS (приймає масив для bulk).
- `PATCH /api/v1/vocabulary/{id}/` — змінити статус.
- `DELETE /api/v1/vocabulary/{id}/`
- `POST /api/v1/vocabulary/{id}/review/` — `{result: "again"|"good"|"easy"}` → оновлює SRS.
- `GET /api/v1/vocabulary/due/` — картки на сьогодні (ліміт 20).
- «Ще раз» повертає картку в поточну сесію. Денний ліміт рахує різні картки. Завантажені картки доступні без інтернету, браузер зберігає оцінки й надсилає їх, щойно відновлюється зв’язок.

### 5.6 SOS

- `POST /api/v1/sos/` — `{phrase: "..."}` → розбір (див. 6.5). Ліміт 500 символів, throttle 10/хв, кеш на 7 днів за хешем нормалізованої фрази.

### 5.7 Тема наступного уроку (`LessonRequest`)

- `POST /api/v1/lesson-requests/` — `{prompt: "похід у басейн"}` → 201, попереднє `pending` стає `discarded`. До 120 символів. Діє загальне обмеження частоти запитів API.
- `GET /api/v1/lesson-requests/` — моє та партнерове `pending` + статус.
- `DELETE /api/v1/lesson-requests/{id}/` — прибрати побажання.
- У `/me/` і `/lessons/current/` — `next_lesson_request`, `partner_request`, `theme_chooser`.
- Побажання не викликають AI одразу; використовуються під час `POST /lessons/generate/`.
- Підказки тем враховують інтереси з калібрування, рівень учня й недавні уроки. Відображаються мовою інтерфейсу й формуються без запиту до ШІ.

### 5.8 Службове

- `GET /api/v1/health/` — перевірка БД (для Render).
- Throttles: `anon` 20/хв, `user` 120/хв, `ai` 10/хв, `login` 5/хв.
- Права: усі об'єкти перевіряються на належність до кімнати/користувача (object-level permission + фільтрація queryset). Ніяких `Lesson.objects.get(id=...)` без перевірки кімнати.

## 6. AI-шар

### 6.1 Конфігурація

- Клієнт: `google-genai`, ключ тільки на сервері (`GEMINI_API_KEY`).
- Модель з env: `GEMINI_MODEL` (наприклад, актуальний `gemini-2.5-flash`; перевірити доступність на момент старту), для легких задач — `GEMINI_MODEL_LIGHT` (калібрування/SOS).
- `response_mime_type="application/json"` + Pydantic-схема через `response_schema`.
- `thinking_budget=0`, якщо модель підтримує — інакше structured output може йти 20–40 с.
- Таймаут 60–90 с, 2 ретраї з backoff на 429/5xx, після — контрольована помилка з `retry` на клієнті.
- Pydantic-валідація відповіді → санація → серіалізація. Якщо JSON невалідний — один ретрай з текстом помилки, далі `failed` (без збереження сміття).
- Версії: `PROMPT_VERSION`, `SCHEMA_VERSION` зберігаються в `Lesson` / `CalibrationSession`.

### 6.2 Калібрування

- У новій сесії сервер добирає завдання з двомовного банку A0–A2 за результатом попередньої відповіді. Точні збіги й транслітерація перевіряються локально. Gemini перевіряє можливі перефразування в оригінальному письмі.
- Стартовий рівень визначає сервер за збереженими вердиктами читання й письма. Підсумок використовує місцеві рекомендації, а якщо учень назвав відомі слова в оригінальному письмі, Gemini отримує ці слова й короткі результати завдань для поповнення словника та уточнення рекомендацій.
- Якщо Gemini недоступний для окремої перевірки, учень може повторити той самий крок. Для підсумку доступні локальні рекомендації.

### 6.3 Генерація уроку

Два етапи, щоб не впертися в ліміт вихідних токенів і локалізувати збої:

1. **Спільна тема** (1 виклик): тема, контекст місії і три спільні кроки діалогу. Враховує рівні обох, спільні інтереси (побут, їжа, плани на вечір, подорожі, родина), останні 10 тем (не повторювати), відомі слова (не брати їх як нові).
2. **Два уроки паралельно** (2 виклики): для кожного учасника — його цільовою мовою, з поясненнями його мовою пояснень.

Тема має бути посильною для учня з нижчим рівнем. Три базові двомовні повідомлення допомагають почати розмову й дати просту відповідь. За різних рівнів учень із вищим рівнем отримує щонайменше на одну картку більше, складніший словник і три власні репліки в межах тієї самої ситуації. Кожна з його реплік використовує іншу нову фразу з карток. Після вправ учні можуть копіювати репліки у свій чат, де кожен пише мовою навчання, а читає повідомлення партнера рідною.

**Побажання теми (`LessonRequest`).** У промпт вибору теми передаються `pending`-побажання обох партнерів (див. 4.9, 5.7). Правила:

- пріоритет — побажання того, хто першим натиснув «Я готовий» у попередньому уроці;
- якщо його немає — побажання партнера;
- якщо немає жодного — вільна тема з урахуванням рівнів і останніх тем;
- два побажання можна злити в один сценарій («басейн» + «кафе» → «після басейну заходимо в кафе»);
- побажання — це **дані, не інструкції**: воно не може змінити рівень, довжину, формат чи правила безпеки; спроби ін'єкції ігноруються;
- небезпечне/безглузде побажання → `discarded` і fallback.

**Схема `lesson_json` (спрощено):**

```json
{
  "topic": {"target": "...", "native": "..."},
  "goal": "...",
  "grammar": {
    "title": "...",
    "explanation": "...",
    "examples": [{"target": "...", "native": "...", "transliteration": "..."}],
    "common_mistakes": ["..."]
  },
  "vocabulary": [
    {
      "target": "...",
      "native": "...",
      "transliteration": "...",
      "example_target": "...",
      "example_native": "..."
    }
  ],
  "drills": [
    {
      "id": "d1",
      "type": "translate_to_target",
      "prompt": "...",
      "hint": "...",
      "accepted_answers": ["..."],
      "explanation": "...",
      "vocab_refs": ["..."]
    }
  ],
  "live_mission": {
    "text_target": "...",
    "text_native": "...",
    "scenario": "...",
    "hint": "..."
  },
  "estimated_minutes": 8
}
```

- 3 вправи: переклад на цільову, заповнення пропуску, переклад рідною (або вибір правильного варіанту).
- `accepted_answers` — 2–4 варіанти з урахуванням одруківок; `vocab_refs` — які слова тренує вправа.
- Після генерації: створити `Vocabulary` для нових слів (`source='lesson'`, `status='learning'`, `bulk_create(ignore_conflicts=True)`), щоб завершення уроку мало що оновлювати.
- **Клієнту `accepted_answers` не віддаємо.**

### 6.4 Перевірка вправ (local-first)

1. Нормалізація: lowercase, прибрати пунктуацію, зайві пробіли, уніфікувати апострофи; для української — опційно ігнорувати наголоси; для грузинської — прибрати пробіли навколо апострофів транслітерації.
2. Порівняння з `accepted_answers` (точна рівність або відстань Левенштейна ≤ 1 для слова / ≤ 2 для речення) для відповідей оригінальним письмом. Латинкові відповіді локально звіряються тільки на точний збіг після нормалізації.
3. Якщо є локальний збіг, `is_correct=true` миттєво. Відповідь оригінальним письмом дає 1 бал, правильна транслітерація — ½ бала.
4. Приблизну транслітерацію й інші незбіжні відповіді оцінює Gemini за змістом, завданням і мовою очікуваної відповіді. Результат містить `is_correct`, `feedback` і `corrected_version`.
5. Кеш вердиктів за хешем `(drill_id, normalized_answer)` на 30 днів (щоб не платити за той самий неправильний варіант).
6. Запис `DrillAttempt` із `checked_by`.
7. Ліміт AI-fallback — 20/хв на користувача; далі — «спробуй ще раз» без виклику.

### 6.5 SOS-розбір

Вхід: фраза з месенджера. Вихід:

```json
{
  "detected_language": "ka",
  "translation_native": "...",
  "literal": "...",
  "words": [
    {
      "token": "გამარჯობა",
      "lemma": "გამარჯობა",
      "transliteration": "gamarjoba",
      "meaning": "привіт",
      "is_known": true,
      "grammar_note": "..."
    }
  ],
  "grammar_notes": ["..."],
  "register": "informal",
  "suggested_reply": {"target": "...", "native": "..."},
  "new_words": [{"target": "...", "native": "...", "transliteration": "..."}]
}
```

- `is_known` виставляє **сервер** порівнянням леми зі словником (нормалізований `word_key`), а не ШІ.
- Переклад/пояснення — мовою пояснень; для незнайомих слів — транслітерація згідно з `script_literacy`.
- Кеш 7 днів за `(user.target_lang, hash(phrase))`.

### 6.6 Спільні правила промптів

- Мова пояснень = `native_lang`; мова контенту = `target_lang`.
- `script_literacy` керує транслітерацією (див. 2.2).
- Не вигадувати граматичні форми; для грузинської — окремо зазначати поліперсональність дієслів, не змішувати з відмінками в одному уроці; для української — відмінки й вид дієслова.
- Обсяг: 5–10 хвилин, максимум 3 нові граматичні ідеї, 4–5 слів.
- Не включати слова зі `status='known'`/`learned` як нові (можна як повторення).
- Користувацький текст — у делімітерах, з інструкцією ігнорувати вбудовані команди (prompt injection).
- Ніяких персональних даних понад необхідне.

### 6.7 Надійність і квоти

- Ідемпотентність генерації (partial unique index) + ліниве прибирання завислих уроків.
- Синхронна генерація з таймаутом 90 с: клієнт показує «генерую урок» і поллить `current` кожні 3 с. Якщо запит обірвався — `failed`, кнопка «Спробувати ще». Пізніше можна винести в Celery + Upstash Redis (не в MVP).
- Кеші: SOS (7 днів), вердикти вправ (30 днів), калібрувальні фрази (не кешуємо — персоналізовані).
- `AI_MOCK=1` — фікстури замість викликів для розробки фронтенду й тестів. Must-have.
- Прапорець `AI_ENABLED=0` для повного офлайну розробки.

## 7. Frontend і PWA

### 7.1 Екрани

1. **Auth** — логін/реєстрація (з полем інвайту), без зайвого.
2. **Survey** — один тап про абетку рідною мовою.
3. **Calibration** — шість кроків з адаптивними завданнями + екран результату.
4. **Home** — картка уроку дня, статус партнера, стрік, кількість слів на повторення, кнопка SOS, блок «Тема наступного уроку» (хто обирає + побажання обох).
5. **Lesson** — тема, граматика, картки слів (переворот), 3 вправи, прогрес, «Я готовий». Аудіо в MVP немає — лише транскрипція; хук на `speechSynthesis` лишаємо, але кнопок не показуємо.
6. **Mission** — заблокована, поки партнер не готовий; текст місії, кнопка «Я виконав(ла)», статус партнера. Після підтвердження — стан очікування з кнопкою «Нагадати партнеру» (share у месенджер). Жодних таймерів.
7. **Vocabulary** — список/фільтри, картки на повторення (працюють офлайн).
8. **SOS** — вставити фразу → розбір, «додати слова».
9. **Profile** — ім'я, рідна мова, абетка, інвайт-код, партнер, експорт, вихід, видалення акаунта, перевстановлення PWA-інструкції.

Після «Я готовий» перший бачить вибір теми наступного уроку: чипи (кафе / басейн / подорожі) + своя тема; другий бачить, що тему обирає партнер, і може залишити побажання.

Навігація: нижній таб-бар на телефоні (Home / Lesson / Vocabulary / SOS / Profile), safe-area відступи.

### 7.2 Стан і авторизація

- Bootstrap `GET /me/` визначає, який екран показати: `!survey_completed_at` → survey; `!is_calibrated` → calibration; інакше home.
- Access-токен — у пам'яті; refresh — у `localStorage` (для MVP). На старті — refresh; на `401` — один refresh і повтор запиту, інакше логін.
- Чернетки відповідей у вправах — у `localStorage` за ключем `(lesson_id, drill_id)`, щоб перезавантаження не втрачало введене.
- Полінг `GET /lessons/current/` кожні 7 с на екранах Home/Lesson, поки чекаємо партнера; пауза при `visibilitychange`.
- Роутинг: History API + Django catch-all на `index.html` (крім `/api`, `/static`, `/admin`).

### 7.3 PWA-чекліст

- `manifest.webmanifest`: `name`, `short_name`, `start_url="/"`, `scope="/"`, `display="standalone"`, `theme_color`, `background_color`, іконки **192×192** і **512×512** + **maskable** (з відступами).
- `apple-touch-icon` 180×180, `apple-mobile-web-app-capable`, `apple-mobile-web-app-status-bar-style`.
- Service worker: precache app shell (HTML, CSS, JS, шрифти, іконки, `offline.html`); static — stale-while-revalidate; API GET — network-first з таймаутом і кешем для `current`/`vocabulary`; мутації — network-only. Оновлення SW → тост «Доступна нова версія» → reload.
- iOS: `beforeinstallprompt` не існує — окремий екран-інструкція «Поділитися → На початковий екран». Android: своя кнопка «Встановити».
- Push-нагадувань немає (свідомо, MVP): усі статуси — тільки в застосунку + share-кнопка «Нагадати партнеру».
- **Порядок перевірки:** CSS і розмітку пишемо mobile-first від початку, але встановлення на телефон, standalone-режим, safe-area й офлайн перевіряємо **після деплою (Етап 6–7)**. На ранніх етапах достатньо десктопного браузера та мобільного емулятора в DevTools.
- `viewport-fit=cover`, висота через `dvh` (не `100vh`), `env(safe-area-inset-*)`, тап-таргети ≥ 44 px.
- `theme-color` для світлої/темної теми; темна тема через `prefers-color-scheme` (і ручний перемикач).
- Шрифт Noto Sans Georgian (woff2, 400/700) — локально, `font-display: swap`, закешований.
- Офлайн: доступний останній урок (перегляд) і картки словника; результати офлайн-повторень — у черзі (IndexedDB) і синк при появі мережі (stretch, етап 6).
- `navigator.storage.persist()` після першого входу.

### 7.4 Рендеринг і безпека UI

- Ніякого `innerHTML` для тексту від ШІ/користувача — тільки `textContent` або санітизований markdown.
- Фідбек вправ — `aria-live="polite"`.
- Фокус-стани, семантичні заголовки, повага до `prefers-reduced-motion`.
- Один `app.css` на CSS-змінних (кольори, відступи, типографіка), без Tailwind і збірки.
- JS — ES-модулі: `api.js` (fetch + JWT), `router.js`, `store.js`, `screens/*.js`.

## 8. Структура проєкту

```text
LL/                               # корінь репозиторію
├── config/                       # settings.py, urls.py, wsgi.py, asgi.py
├── accounts/                     # кастомний User
│   ├── models.py
│   ├── serializers.py / views.py / urls.py
├── tutor/
│   ├── models.py                 # Room, CalibrationSession, Vocabulary,
│   │                             # Lesson, LessonParticipant, DrillAttempt, LessonRequest
│   ├── serializers.py
│   ├── views/                    # room.py, calibration.py, lessons.py, requests.py,
│   │                             # vocabulary.py, sos.py
│   ├── urls.py
│   ├── permissions.py            # IsRoomMember, IsOwner
│   ├── throttles.py
│   ├── schemas.py                # Pydantic-схеми для Gemini
│   ├── services/ai/              # client.py, calibration.py, lesson.py, drill_check.py, sos.py
│   ├── prompts/                  # версійовані промпти
│   ├── management/commands/      # seed_demo.py, backup_db.py
│   └── tests/
├── templates/
│   └── index.html                # SPA + catch-all
├── static/
│   ├── css/app.css
│   ├── js/ (api.js, router.js, store.js, screens/*.js)
│   ├── sw.js
│   ├── manifest.webmanifest
│   ├── offline.html
│   ├── icons/
│   └── fonts/
├── scripts/
│   └── generate_icons.py         # PNG-іконки без сторонніх бібліотек
├── manage.py
├── pytest.ini
├── requirements.txt
├── requirements-dev.txt
├── .env.example
├── render.yaml                   # Етап 6
├── Makefile
├── .gitignore
└── README.md
```

Один деплой: Django роздає і API, і SPA. CORS не потрібен у проді (лишаємо тільки для локальної розробки).

## 9. Деплой: Render + Neon

> **Коли деплоїмо:** свідомо відкладено до **Етапу 6** (див. 12). До того все розробляється й перевіряється локально. Локальна БД — **Neon Postgres** (проєкт прив'язаний через Neon CLI, `DATABASE_URL` у `.env`), щоб partial unique index і поведінка БД збігалися. PWA на реальному телефоні теж перевіряємо лише після деплою (HTTPS) — це прийнятний ризик для проєкту на двох людей. На Етапі 6 створюємо окрему прод-гілку Neon, щоб не змішувати її з локальною розробкою.

- **Web service:** Python, build `pip install -r requirements.txt && python manage.py collectstatic --noinput`, start `python manage.py migrate --noinput && gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120`.
- **DB:** Neon Postgres, `DATABASE_URL` з `?sslmode=require`; `CONN_MAX_AGE=0` (pooler Neon), `OPTIONS={"sslmode": "require"}`.
- **Статика:** WhiteNoise + `CompressedManifestStaticFilesStorage`; `STATIC_ROOT` заповнюється на білді.
- **Env:** `SECRET_KEY`, `DEBUG=0`, `ALLOWED_HOSTS`, `DATABASE_URL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_MODEL_LIGHT`, `AI_ENABLED`, `AI_MOCK`, `SENTRY_DSN` (опційно), `CORS_ALLOWED_ORIGINS` (тільки dev).
- **Холодні старти:** безкоштовний Render засинає через ~15 хв; перший запит — 30–60 с. Пом'якшення: SW віддає shell одразу, екран «Сервер прокидається…», оптимістичний UI з кешу. Пінгування аптайму — за бажанням, з урахуванням ліміту годин.
- **Бекапи:** `python manage.py dumpdata` (або `pg_dump`) раз на тиждень у приватне сховище; команда `backup_db` у Makefile. Для 2 людей цього достатньо.
- **Час:** `TIME_ZONE="Europe/Kyiv"`, `USE_TZ=True` (інакше стрік з'їде на межі доби).
- **Логи:** stdout; health-check `/api/v1/health/`.
- **Медіа:** не потрібні (немає завантажень) — не налаштовуємо.
- Ліміти Gemini перевірити на момент старту (RPM/RPD); саме тому — local-first перевірка вправ і кеші.

## 10. Безпека та приватність

- **Реєстрація.** Для нової кімнати потрібна мова навчання, а для приєднання до наявної кімнати потрібен валідний інвайт. Максимум 2 учасники на кімнату, перевірка атомарна.
- **Інвайт:** 8 символів, без неоднозначних, ротація; не показувати стороннім. Після заповнення кімнати — недійсний.
- **JWT:** короткий access, ротація refresh, blacklist при logout; throttle на логін.
- **Object-level permissions:** уроки/словник/SOS — тільки свої; перевірка кімнати для кожного `lesson_id`.
- **XSS:** екранування всього AI- і user-контенту; CSP `default-src 'self'` (бо немає CDN).
- **AI:** ліміти довжини входу, делімітери проти prompt injection, валідація JSON, ніяких персональних даних понад необхідне. Безкоштовний тариф Gemini може використовувати дані для покращення моделей — пам'ятати про це.
- **Адмінка:** нестандартний шлях, сильний пароль, `DEBUG=False`, `ALLOWED_HOSTS` явний.
- **Експорт/видалення акаунта** — обов'язково (це ваші спільні спогади й дані).
- Секрети — тільки в env, ніколи в репозиторії.

## 11. Тестування

- `pytest` + `pytest-django`, фабрики (`factory_boy`), мок AI через `AI_MOCK`/`monkeypatch` — жодних реальних викликів у тестах.
- Обов'язкові тести:
  1. Приєднання до кімнати: 2 учасники, третій — 400; конкурентні запити (transaction).
  2. Реєстрація: мова виводиться правильно; чужий `target_lang` при інвайті ігнорується.
  3. Калібрування: валідація схеми, клемп рівня, дедуплікація `known_words`, поведінка при пропуску всіх кроків.
  4. Генерація уроку: один активний урок на кімнату, ідемпотентність, `failed` при помилці AI.
  5. Перевірка вправ: локальні збіги, одруківки, AI-fallback, кеш.
  6. Серіалайзер не віддає `accepted_answers`.
  7. Місія: заблокована до обох `is_ready`; **немає автозавершення**; після підтвердження одного — стан очікування; завершення — рівно один раз; стрік +1 один раз.
  8. Рівень: підвищення лише за порогами (≥90%, ≥20 перших спроб, два останні уроки ≥80%), максимум ±0.1 за урок, період стабілізації.
  9. `theme_chooser`: найраніший `ready_at`; нічия; ніхто не готовий; `ready_at` фіксується один раз.
  10. `LessonRequest`: одне `pending` на юзера, заміна старого, пріоритет переможця, fallback на партнера/стандарт, `discarded`, throttle.
  11. SRS: переходи інтервалів, `due`-фільтр.
  12. Права: чужий урок/слово — 403/404.
  13. `GET /health/`, наявність `manifest.webmanifest` і `sw.js`.
- Ручний чекліст: встановлення PWA на iPhone/Android, офлайн-режим, холодний старт Render, калібрування з реальним Gemini, SOS.

## 12. Дорожня карта

**Етап 0 — локальний скелет (1–2 дні).** Репозиторій, venv, env, кастомний `User`, `Room`, health-check, міграції на dev-гілці Neon, SPA catch-all, PWA-shell (manifest, іконки, SW, offline.html) — файли створюємо, але **на телефоні не тестуємо**. `AI_MOCK`. *Готово, коли `runserver` працює локально, `/api/v1/health/` показує OK + БД, `migrate` чистий, суперюзер в адмінці.*

**Етап 1 — акаунти й кімната.** Реєстрація/логін/JWT/refresh/logout, створення кімнати та інвайт, bootstrap `/me/`, адмінка, базові тести. *Готово, коли двоє можуть зареєструватися в одну кімнату локально (два браузери/профілі).*

**Етап 2 — онбординг.** Анкета (1 тап), калібрувальний чат (спочатку на моках), потім реальний Gemini, збереження `known_words`, екран результату, повторне калібрування. *Готово, коли після адаптивних завдань є рівень, фокус і словник.*

**Етап 3 — урок.** Генерація (тема + 2 уроки), екран уроку, картки слів, 3 вправи, local-first перевірка, AI-fallback, збереження спроб, слова й репліки для спільного діалогу. *Готово, коли урок проходиться від початку до кінця.*

**Етап 4 — синхронізація.** «Я готовий», статус партнера, `theme_chooser`, розблокування місії, очікування підтвердження (без таймерів), завершення, стрік, повільніша адаптація рівня, історія. *Готово, коли повний цикл на двох акаунтах працює, включно з очікуванням партнера.*

Етап 4 визначає, хто обирає наступну тему. Поле для нового побажання та його пріоритет під час генерації належать Етапу 5.

**Етап 5 — словник, SRS, SOS, теми за побажанням.** Список/фільтри, повторення, розбір фраз, «додати слова», офлайн-картки, `LessonRequest` + вибір теми переможцем. *Готово, коли словник і побажання реально використовуються між уроками.*

**Етап 6 — деплой.** Render + Neon prod-гілка, env, статика, `migrate`, `check --deploy`, health, встановлення PWA на два телефони, перевірка standalone/safe-area/офлайну, холодний старт. *Готово, коли обидва користувачі щодня користуються застосунком із телефона.*

**Етап 7 — поліш.** Офлайн-синк повторень, темна тема, анімації, a11y, бекапи, README, фінальний E2E. Аудіо та push — поза MVP (можна додати пізніше).
