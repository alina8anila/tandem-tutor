# Технічне завдання (Project Blueprint): Contextual Tandem Language Tutor (Django + DRF + JWT)

## 1. Історія та Мета проєкту (Контекст для розробки)
У мене є хлопець з Грузії, і ми хочемо вивчити мови одне одного (я вчу грузинську, він — українську). У нас немає жорсткого дедлайну «за місяць» — головна мета проєкту: вчити мови у власному темпі, системно, ефективно та з живим застосуванням у нашому щоденному спілкуванні.

Проєкт має бути реалізований на **Django + Django REST Framework** (оскільки я добре знаю цей стек і працювала з ним в університеті).

**Суть продукту:**
Мінімалістичний веб-додаток, де весь навчальний контент, калібрування початкового рівня, перевірка вправ та розбір фраз генеруються динамічно через Gemini API (`gemini-2.5-flash` або `gemini-3.5-flash-lite`) із використанням Structured Outputs (JSON Schema).

**Головна механіка (Синхронізація):**
ШІ генерує спільну мікро-тему для нас двох (спираючись на поточний рівень кожного та вже вивчений словник), дає короткий інтерактивний тренажер на 5–10 хвилин, а після того як обоє пройшли вправи — відкриває спільну «секретну місію»: конкретне завдання, що написати або сказати одне одному в нашому реальному месенджері. Прогрес не обмежений штучними тижнями — складність росте поступово й адаптивно.

## 2. Технологічний стек (орієнтований на 100% безкоштовний деплой)
- **Backend:** Python 3.11+, Django 5+, Django REST Framework (DRF), `django-cors-headers`.
- **Auth:** JWT-авторизація через `djangorestframework-simplejwt` (два окремі акаунти з логіном і паролем).
- **Database:** PostgreSQL (хмарний інстанс Supabase/Neon через `dj-database-url` та `psycopg2-binary`), стандартні Django migrations (`makemigrations` / `migrate`).
- **AI SDK:** Офіційний SDK `google-genai` (`from google import genai`, `types.GenerateContentConfig` з `response_schema`).
- **Frontend:** Мінімалістичний mobile-first SPA на базі HTML5 + Tailwind CSS (CDN) + Alpine.js (CDN) або Vanilla JS. Може роздаватися через Django templates/static або окремо на Vercel.

## 3. Архітектура бази даних (Django Models)
Створи 4 моделі у додатку `tutor`:

1. `Room` (спільна кімната пари):
   - `id`: UUIDField (PK, default=uuid.uuid4)
   - `invite_code`: CharField(max_length=12, unique=True) — код, за яким другий партнер приєднується до кімнати при реєстрації
   - `streak_days`: IntegerField(default=0)
   - `created_at`: DateTimeField(auto_now_add=True)

2. `User` (успадковується від `AbstractUser`):
   - `room`: ForeignKey(Room, on_delete=models.SET_NULL, null=True, related_name='members')
   - `native_lang`: CharField(max_length=5, choices=[('uk', 'Ukrainian'), ('ka', 'Georgian')])
   - `target_lang`: CharField(max_length=5, choices=[('ka', 'Georgian'), ('uk', 'Ukrainian')])
   - `cefr_level`: CharField(max_length=10, default='A0.0')
   - `script_literacy`: BooleanField(default=False) — чи вміє читати алфавіт мови, яку вчить
   - `starting_focus`: TextField(blank=True) — рекомендація ШІ після калібрування
   - `is_calibrated`: BooleanField(default=False)

3. `Vocabulary` (індивідуальний прогрес слів кожного партнера):
   - `user`: ForeignKey(User, on_delete=models.CASCADE, related_name='vocabulary')
   - `word_target`: TextField()
   - `word_native`: TextField()
   - `transliteration`: TextField(blank=True)
   - `status`: CharField(max_length=20, default='learning') (`'learning'` | `'learned'`)
   - `times_practiced`: IntegerField(default=0)
   - `last_practiced`: DateTimeField(auto_now=True)

4. `Session` (поточна синхронізована сесія пари):
   - `id`: UUIDField(PK, default=uuid.uuid4)
   - `room`: ForeignKey(Room, on_delete=models.CASCADE, related_name='sessions')
   - `topic`: TextField()
   - `user1`: ForeignKey(User, on_delete=models.CASCADE, related_name='sessions_as_p1')
   - `user2`: ForeignKey(User, on_delete=models.CASCADE, related_name='sessions_as_p2')
   - `user1_lesson_json`: JSONField()
   - `user2_lesson_json`: JSONField()
   - `user1_ready`: BooleanField(default=False) — чи пройшов тренажер на сайті
   - `user2_ready`: BooleanField(default=False)
   - `is_completed`: BooleanField(default=False) — чи підтвердили обоє виконання місії в месенджері
   - `created_at`: DateTimeField(auto_now_add=True)

## 4. API Ендпоінти (Django REST Framework)

### Авторизація та Профіль (`/api/auth/`)
- `POST /api/auth/register/` — реєстрація акаунта (`username`, `password`, `native_lang`, `target_lang`, опціонально `invite_code`: якщо код не передано — створюється нова `Room` і генерується `invite_code`; якщо передано — юзер приєднується до існуючої кімнати). Повертає JWT токени + дані юзера.
- `POST /api/auth/login/` — стандартний JWT login (`TokenObtainPairView`).
- `GET /api/auth/me/` — повертає профіль поточного юзера (`request.user`), дані партнера по `room`, `invite_code`, `streak_days` та поточну активну (незавершену) сесію.

### Онбординг та Калібрування рівня
- `POST /api/calibrate/` — приймає `script_literacy: bool` та `answers: list[dict]` (3 відповіді на стартові калібрувальні питання рідною мовою). Викликає Gemini API (`CalibrationResult` schema), оновлює `User` (`is_calibrated=True`, `cefr_level`, `starting_focus`) і зберігає вже відомі слова в `Vocabulary` зі статусом `'learned'`.

### Синхронізовані уроки та Тренажер
- `POST /api/sessions/generate/` — бере обох учасників кімнати, їхні `cefr_level`, `script_literacy` та останні 25 слів із `Vocabulary`. Викликає Gemini API (`SyncedSessionSchema`) для генерації дзеркальних уроків (1 граматична модель + 4–5 слів + 3 вправи `practice_drills` + `live_mission` для месенджера). Зберігає в `Session`.
- `POST /api/sessions/{session_id}/check-drill/` — перевіряє відповідь юзера на вправу через Gemini (м'яка перевірка: враховує одруківки та відсутність наголосів/діакритики). Повертає `{"is_correct": bool, "feedback": str, "corrected_version": str}`.
- `POST /api/sessions/{session_id}/ready/` — позначає поточного юзера (`user1_ready` або `user2_ready`) як готового після проходження вправ. Коли обидва `True`, на екрані відкривається «Секретна місія».
- `POST /api/sessions/{session_id}/complete/` — завершує сесію (`is_completed=True`), переводить слова сесії у статус `'learned'`, збільшує `streak_days`.

### Утиліта «SOS Перекладач-розбір»
- `POST /api/sos/` — приймає `phrase` (повідомлення з месенджера), дістає відомі слова юзера з `Vocabulary`, викликає Gemini для пословного розбору з підсвіткою відомих/нових слів (`is_known: bool`) та граматичним поясненням і повертає JSON.

## 5. Структура проєкту
```text
tandem-tutor/
├── config/                    # Налаштування Django (settings.py, urls.py, wsgi.py)
├── tutor/
│   ├── models.py              # Room, User, Vocabulary, Session
│   ├── serializers.py         # DRF серіалізатори
│   ├── schemas.py             # Pydantic-схеми для Gemini Structured Outputs
│   ├── ai_service.py          # Сервіс викликів google-genai та системні промпти
│   ├── views.py               # APIViews
│   ├── urls.py
│   └── admin.py               # Реєстрація моделей в адмінці
├── frontend/
│   ├── index.html             # SPA (Tailwind CSS + Alpine.js)
│   └── app.js                 # Логіка JWT, екрани: Login/Register -> Калібрування -> Урок -> Місія + Вкладка SOS
├── manage.py
├── requirements.txt
└── .env.example