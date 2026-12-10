"""Налаштування для тестів.

Тести ганяємо через пряме (unpooled) з'єднання Neon: PgBouncer у pooler'і
тримає сесії, і `DROP DATABASE` тестової бази падає з
"database ... is being accessed by other users".
"""

from config.settings import *  # noqa: F401,F403
from config.settings import DATABASES, env

_unpooled = env("DATABASE_URL_UNPOOLED", default="")
if _unpooled:
    DATABASES = {"default": env.db_url_config(_unpooled)}
    DATABASES["default"]["CONN_MAX_AGE"] = 0

# У тестах не хочемо накопичувати лічильники throttle між кейсами.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}}

# Жодних мережевих викликів Gemini у тестах: тільки детермінований мок.
AI_MOCK = True
AI_ENABLED = True
