import logging
import sys

from django.apps import AppConfig
from django.conf import settings


class TutorConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'tutor'

    def ready(self):
        # Один рядок при старті runserver: одразу видно, чи реальний Gemini.
        if "runserver" not in sys.argv:
            return
        ai_mode = "mock" if settings.AI_MOCK or not settings.AI_ENABLED else "real"
        logging.getLogger("tutor.startup").info(
            "AI mode: %s (AI_ENABLED=%s, AI_MOCK=%s, model=%s)",
            ai_mode,
            settings.AI_ENABLED,
            settings.AI_MOCK,
            settings.GEMINI_MODEL,
        )
