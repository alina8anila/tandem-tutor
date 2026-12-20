# Tandem Tutor

Мінімалістичний mobile-first застосунок для пари, яка вчить мови одне одного
(українська ↔ грузинська). Django 5 + DRF + JWT, PWA без CDN і збірки,
генерація контенту через Gemini API.

Повний технічний план — у [`plan.md`](plan.md).

## Статус

**Етап 3 — генерація уроку та вправи.** Готово:

- спільна тема + два персональні уроки паралельно, соло-режим;
- три вправи на урок, локальна перевірка й AI-fallback, словник уроку;
- генерація ідемпотентна, збій → `failed`, застарілі сесії прибираються ліниво;
- `GET /lessons/current/`, відповіді на вправи, повторне проходження.

Раніше, **Етап 2 — онбординг, калібрування й словник**:

- анкета з одного питання (`script_literacy`) + мова пояснень;
- калібрувальна сесія з 7 кроків у БД: теми → слова → 5 адаптивних завдань;
- для `script_literacy=none` — лише читання з транскрипцією, рівень визначає
  ШІ в межах `A0.0–B1.0`; для решти працює локальний `placement_level`;
- слова приймаються оригінальним письмом, латиницею або кирилицею; Gemini
  приводить їх до оригінального письма й додає переклад;
- рівень клемпиться до `A0.0–B1.0`, слова з відповідей потрапляють у `Vocabulary`;
- повторне калібрування з головної або екрана результату;
- SPA-екрани: анкета → калібрування → результат → головна;
- фолбеки: статичний банк фраз, локальний профіль `A0.0` без ШІ, retry при збої.

Раніше, **Етап 1 — акаунти, JWT і кімната пари**:

- кастомний `User` (`AUTH_USER_MODEL`) і модель `Room`;
- реєстрація за username з опційним інвайт-кодом, вхід, refresh, logout
  (SimpleJWT, access 15 хв, refresh 30 днів, ротація + blacklist);
- кімната пари: `GET /api/v1/room/`, `POST /api/v1/room/rotate-invite/`;
- `GET /api/v1/health/` з перевіркою БД;
- PWA-shell: `manifest.webmanifest`, `sw.js`, `offline.html`, іконки.

Під час реєстрації порожнє поле інвайту створює нову кімнату. За кодом
користувач приєднується до наявної кімнати, а сервер визначає його мову
навчання. Спроба приєднатися до заповненої кімнати повертає `400`.

Деплой на Render і перевірка PWA на телефоні належать до етапу 6.

## Швидкий старт

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

cp .env.example .env        # заповнити DATABASE_URL (Neon dev-гілка)
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Відкрити <http://127.0.0.1:8000/>.

### База даних

Основна БД — **Postgres у Neon**. Проєкт уже прив'язаний через Neon CLI:

- `.neon` — лінк на проєкт/гілку (локальний файл, у git не йде);
- `.env` — `DATABASE_URL` (pooled, для застосунку) і
  `DATABASE_URL_UNPOOLED` (пряме з'єднання, для міграцій і тестів);
- тести використовують `config.settings_test`, який бере unpooled-рядок, щоб
  PgBouncer не блокував `DROP DATABASE` тестової бази.

Переприв'язати або оновити змінні:

```bash
neon login
neon init -y --no-config --agent opencode \
  --org-id org-restless-paper-78320390 \
  --project-id orange-night-16461154
```

Локальний `.env` використовує гілку **`development`**. Для Render потрібні
обидва рядки підключення з гілки **`production`**.

Якщо `DATABASE_URL` порожній, локально використовується SQLite — це лише
тимчасовий фолбек для швидкого старту. Partial unique index (один активний
урок на кімнату) працює **тільки в Postgres**, тому для реальної розробки
Neon обов'язковий.

## Команди

```bash
make run             # runserver
make migrate         # застосувати міграції
make makemigrations  # створити й перевірити міграції
make test            # pytest
make check           # django check
make icons           # перегенерувати PNG-іконки
```

## Структура

```text
config/      # налаштування, urls, wsgi/asgi
accounts/    # кастомний User, auth API (serializers, views, urls)
tutor/       # Room, CalibrationSession, Vocabulary, health/PWA
tutor/services/  # level + calibration state machine
tutor/services/ai/  # Gemini client, prompts, schemas, mock
templates/   # index.html (SPA shell)
static/      # css, js (api, screens), sw.js, manifest, offline.html, icons
scripts/     # генерація іконок
```

## AI

- `AI_ENABLED=0` або `AI_MOCK=1` — усе працює детерміновано, без мережі
  (так ганяються тести).
- `AI_ENABLED=1` + `AI_MOCK=0` + `GEMINI_API_KEY` — реальні виклики Gemini.
- `GEMINI_MODEL=gemini-3.5-flash` — уроки; `GEMINI_MODEL_LIGHT=gemini-3.5-flash-lite`
  — калібрування й короткі задачі.
- Для легких задач клієнт пробує `thinking_budget=0`; якщо модель його не
  підтримує (`400 INVALID_ARGUMENT`), автоматично повторює без нього.
- 2 ретраї з backoff на `429/5xx`, таймаут 90 с. Помилка оцінки → `502`
  `{"code":"ai_failed"}` і кнопка повтору в UI (відповіді не втрачаються).

## Корисні ендпоінти

Auth (усі під `/api/v1/auth/`):

- `POST register/` — реєстрація зі створенням нової кімнати або приєднанням за інвайтом.
- `POST login/` — `{access, refresh, user}` (throttle 5/хв);
- `POST refresh/` — оновлення access (з ротацією refresh);
- `POST logout/` — refresh у blacklist.

Дані:

- `GET /api/v1/me/` — профіль, кімната, партнер, `next_screen`;
- `PATCH /api/v1/me/` — `display_name`, `explanation_lang`, `script_literacy`;
- `GET /api/v1/room/` — кімната й учасники;
- `POST /api/v1/room/rotate-invite/` — новий код, поки кімната не повна;
- `POST /api/v1/onboarding/survey/` — `{script_literacy, explanation_lang?}`;
- `POST /api/v1/calibration/start/` — створити або відновити активну сесію;
- `GET /api/v1/calibration/{id}/` — стан сесії (для resume);
- `POST /api/v1/calibration/{id}/answer/` — `{step, answers: [...], topics?}` →
  наступний крок або фінальний профіль (на 7-му кроці);
- `POST /api/v1/calibration/{id}/restart/` — почати сесію заново;
- `POST /api/v1/lessons/generate/` — `{solo?}`; ідемпотентно створює урок;
- `GET /api/v1/lessons/current/` — поточний урок пари або соло;
- `GET /api/v1/lessons/{id}/` — повний урок без правильних відповідей;
- `POST /api/v1/lessons/{id}/drills/{drill_id}/answer/` — перевірка вправи;
- `GET /api/v1/health/` — стан сервера й БД;
- `/admin/` — адмінка (шлях задається `ADMIN_URL`);
- `/sw.js`, `/manifest.webmanifest`, `/offline.html` — PWA-файли в корені,
  щоб service worker мав scope `/`.

## Деплой на Render

1. У Render відкрий **New → Blueprint** і вибери GitHub-репозиторій та гілку
   `main`. Налаштування сервісу підхопляться з `render.yaml`.
2. У формі Render заповни змінні:

   | Змінна | Значення |
   | --- | --- |
   | `SECRET_KEY` | Новий випадковий ключ. Згенеруй командою `python3 -c 'import secrets; print(secrets.token_urlsafe(64))'`. |
   | `DATABASE_URL` | Pooled URL для `production`. Отримай командою `neon connection-string production --pooled`. |
   | `DATABASE_URL_UNPOOLED` | Direct URL для тієї ж гілки. Отримай командою `neon connection-string production`. |
   | `GEMINI_API_KEY` | Ключ Gemini з локального `.env` або ключ окремого проєкту Gemini. |
   | `GEMINI_MODEL`, `GEMINI_MODEL_LIGHT` | Значення з локального `.env`. |

3. Після запуску відкрий HTTPS-адресу сервісу й перевір `/api/v1/health/`.
   Очікувані значення — `status: ok`, `db: ok` і `ai_mode: real`.
4. З двох акаунтів пройди парний урок до кінця. На телефонах перевір установку
   PWA, офлайн-повторення та копіювання запиту для Gemini.

## Резервні копії

Раз на тиждень запусти `make backup_db` з кореня проєкту. Команда бере пряме
підключення до `production` із прив’язаного проєкту Neon, створює PostgreSQL
архів у `backups/` і перевіряє, що `pg_restore` читає його структуру.
Файл містить дані застосунку. Зберігай копію у своєму приватному сховищі.

Потрібні авторизований Neon CLI і клієнтські утиліти PostgreSQL 18 або новіші.
Якщо утиліт немає в `PATH`, команда використовує доступний Docker з образом
`postgres:18`. Для утиліт в окремому каталозі можна задати `PG_BIN_DIR`.

Для пробного відновлення створи тимчасову гілку в Neon із терміном дії й
порожню базу на ній. Вкажи архів, назву гілки й бази:

```bash
make verify_backup BACKUP_FILE=backups/production-20261220T010000000000Z.dump \
  RESTORE_BRANCH=backup-verification RESTORE_DATABASE=restored_tandem
```

Підстав фактичну назву архіву. Команда
відновлює його однією транзакцією й показує кількість записів у ключових
таблицях. Перевірка вимагає порожню базу поза гілками `production` і
`development`.
