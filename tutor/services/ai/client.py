"""Тонкий клієнт Gemini зі structured output, ретраями й безпечними помилками."""

import json
import logging
import time

from django.conf import settings
from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT_MS = 90_000
MAX_SERVER_RETRIES = 2


class AIError(RuntimeError):
    """Контрольована помилка AI-шару (на клієнт віддаємо без деталей)."""


class AIContentError(AIError):
    """Gemini повернув JSON, що не відповідає схемі."""


def validation_message(exc):
    if isinstance(exc, ValidationError):
        return "; ".join(
            f"{'.'.join(map(str, item['loc']))}: {item['msg']}"
            for item in exc.errors(include_input=False, include_url=False)[:12]
        )
    return "Очікується валідний JSON"


_client: genai.Client | None = None


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(
            api_key=settings.GEMINI_API_KEY,
            http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS),
        )
    return _client


def _error_code(exc: Exception) -> int | None:
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code
    status = getattr(exc, "status_code", None)
    return status if isinstance(status, int) else None


def _is_invalid_argument(exc: Exception) -> bool:
    return _error_code(exc) == 400 or "INVALID_ARGUMENT" in str(exc)


def _is_retryable(exc: Exception) -> bool:
    if _error_code(exc) in (429, 500, 502, 503, 504):
        return True
    message = str(exc)
    return "RESOURCE_EXHAUSTED" in message or "UNAVAILABLE" in message


def _call(model: str, prompt: str, schema: type[BaseModel], *, thinking: bool, temperature: float) -> dict:
    config = {
        "response_mime_type": "application/json",
        "response_schema": schema,
    }
    if model.removeprefix("models/") == "gemini-3.8-flash":
        if thinking:
            config["thinking_config"] = types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
    else:
        config["temperature"] = temperature
        if thinking:
            config["thinking_config"] = types.ThinkingConfig(thinking_budget=0)

    response = _get_client().models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(**config),
    )

    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, BaseModel):
        data = parsed.model_dump()
    elif isinstance(parsed, dict):
        data = parsed
    else:
        data = json.loads(response.text or "")

    return schema.model_validate(data).model_dump()


def generate_json(
    prompt: str,
    schema: type[BaseModel],
    *,
    light: bool = False,
    temperature: float = 0.4,
    retry_invalid: bool = True,
) -> tuple[dict, str]:
    """Повертає (валідований dict, назва моделі). Кидає AIError."""
    if not settings.AI_ENABLED:
        raise AIError("AI вимкнено (AI_ENABLED=0)")
    if not settings.GEMINI_API_KEY:
        raise AIError("Не заданий GEMINI_API_KEY")

    model = settings.GEMINI_MODEL_LIGHT if light else settings.GEMINI_MODEL
    thinking = True
    server_retries = 0
    parse_retried = False

    while True:
        try:
            return _call(
                model,
                prompt,
                schema,
                thinking=thinking,
                temperature=temperature,
            ), model
        except AIError:
            raise
        except Exception as exc:  # noqa: BLE001 - перетворюємо на контрольовану
            if thinking and _is_invalid_argument(exc):
                # Деякі моделі (напр. flash-lite) не підтримують thinking_budget=0.
                thinking = False
                continue
            if _is_retryable(exc) and server_retries < MAX_SERVER_RETRIES:
                server_retries += 1
                time.sleep(1.5 * server_retries)
                continue
            if isinstance(exc, (ValidationError, json.JSONDecodeError)):
                message = validation_message(exc)
                if retry_invalid and not parse_retried:
                    parse_retried = True
                    prompt += f"\nВиправ формат попередньої відповіді: {message}"
                    continue
                raise AIContentError(message) from exc
            logger.warning("Gemini call failed: %s (%s)", type(exc).__name__, _error_code(exc))
            raise AIError("Gemini недоступний або повернув невалідну відповідь") from exc
