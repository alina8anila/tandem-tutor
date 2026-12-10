# Tandem Tutor

Мінімалістичний mobile-first застосунок для пари, яка вчить мови одне одного
(українська ↔ грузинська). Django 5 + DRF + JWT, PWA без CDN і збірки,
генерація контенту через Gemini API.

Повний технічний план — у [`plan.md`](plan.md).

## Статус

**Етап 1 — акаунти, JWT і кімната пари.** Готово:

- Django-проєкт `config`, застосунки `accounts` і `tutor`;
- кастомний `User` (`AUTH_USER_MODEL`) і модель `Room`;
- реєстрація за username з опційним інвайт-кодом, вхід, refresh, logout
  (SimpleJWT, access 15 хв, refresh 30 днів, ротація + blacklist);
- `GET /api/v1/me/` — bootstrap профілю, кімнати й партнера;
- кімната пари: `GET /api/v1/room/`, `POST /api/v1/room/rotate-invite/`;
- мінімальний SPA-UI: екран входу/реєстрації та головна-заглушка;
- `GET /api/v1/health/` з перевіркою БД;
- PWA-shell: `manifest.webmanifest`, `sw.js`, `offline.html`, іконки;
- тести бекенду (реєстрація, JWT-цикл, кімната, інвайт).

Правила кімнати: перший користувач створює кімнату без інвайту; наступні
приєднуються лише за кодом, і сервер сам визначає їхню мову навчання.
Третій учасник отримує `400`, реєстрація без інвайту після першого — `403`.

Деплой на Render і перевірка PWA на телефоні — **Етап 6** (свідомо відкладені).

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

Зараз лінк веде на дефолтну гілку **`production`**. Оскільки деплою ще немає,
локальна розробка йде прямо в ній; окрему прод-гілку створимо на Етапі 6.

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
tutor/       # Room, health/PWA, views/ (core, room)
templates/   # index.html (SPA shell)
static/      # css, js (api, screens), sw.js, manifest, offline.html, icons
scripts/     # генерація іконок
```

## Корисні ендпоінти

Auth (усі під `/api/v1/auth/`):

- `POST register/` — реєстрація; без інвайту — лише перший користувач;
- `POST login/` — `{access, refresh, user}` (throttle 5/хв);
- `POST refresh/` — оновлення access (з ротацією refresh);
- `POST logout/` — refresh у blacklist.

Дані:

- `GET /api/v1/me/` — профіль, кімната, партнер, `next_screen`;
- `GET /api/v1/room/` — кімната й учасники;
- `POST /api/v1/room/rotate-invite/` — новий код, поки кімната не повна;
- `GET /api/v1/health/` — стан сервера й БД;
- `/admin/` — адмінка (шлях задається `ADMIN_URL`);
- `/sw.js`, `/manifest.webmanifest`, `/offline.html` — PWA-файли в корені,
  щоб service worker мав scope `/`.

## Подальші кроки

1. **Етап 2** — анкета й калібрувальний чат.
2. **Етап 3** — генерація уроку та вправи.
3. **Етап 4** — синхронізація, місія, тема переможця.
4. **Етап 5** — словник, SRS, SOS, `LessonRequest`.
5. **Етап 6** — деплой на Render + Neon, PWA на телефонах.
6. **Етап 7** — поліш.
