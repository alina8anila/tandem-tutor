"""Стан-машина калібрування: сесія, кроки, збереження профілю."""

import json
import logging
import re

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from tutor.models import CalibrationSession, Vocabulary, normalize_word
from tutor.services import adaptive_calibration
from tutor.services.checks import is_romanized
from tutor.services.ai import client as ai_client
from tutor.services.ai import calibration as ai_calibration
from tutor.services.ai.phrases import (
    STEP_FIELDS,
    calibration_copy,
    fallback_phrases,
    step3_source,
)
from tutor.services.languages import teaching_language, uses_teaching_script
from tutor.services.level import MAX_CALIBRATION_LEVEL, clamp_level

logger = logging.getLogger(__name__)

PROMPT_VERSION = "cal-v2"
LEGACY_TOTAL_STEPS = 3
MAX_ANSWER_LENGTH = 2000
MAX_KNOWN_WORDS = 50


class CalibrationError(Exception):
    def __init__(self, detail: str, status: int = 400, code: str = "calibration_error"):
        super().__init__(detail)
        self.detail = detail
        self.status = status
        self.code = code


# --- Сесія -------------------------------------------------------------------


def start_session(user) -> tuple[CalibrationSession, bool]:
    if not user.survey_completed_at:
        raise CalibrationError("Спочатку заповни анкету", code="survey_required")

    active = (
        CalibrationSession.objects.filter(
            user=user, status=CalibrationSession.Status.IN_PROGRESS
        )
        .select_related("user")
        .first()
    )
    if active:
        if active.prompt_version != PROMPT_VERSION and active.step == 1 and not active.answers:
            CalibrationSession.objects.filter(
                pk=active.pk, status=CalibrationSession.Status.IN_PROGRESS,
                prompt_version=active.prompt_version, step=1, answers=[], questions=[],
            ).update(prompt_version=PROMPT_VERSION)
            active.refresh_from_db()
        return active, False

    try:
        with transaction.atomic():
            session = CalibrationSession.objects.create(
                user=user, prompt_version=PROMPT_VERSION
            )
        return session, True
    except IntegrityError:
        # Паралельний запит уже створив активну сесію.
        session = CalibrationSession.objects.get(
            user=user, status=CalibrationSession.Status.IN_PROGRESS
        )
        return session, False


def get_session(user, session_id) -> CalibrationSession:
    session = (
        CalibrationSession.objects.filter(id=session_id, user=user)
        .select_related("user")
        .first()
    )
    if session is None:
        raise CalibrationError("Сесію не знайдено", status=404)
    return session


@transaction.atomic
def restart_session(session: CalibrationSession) -> CalibrationSession:
    session = CalibrationSession.objects.select_for_update().get(pk=session.pk)
    if session.status == CalibrationSession.Status.COMPLETED:
        raise CalibrationError("Сесія вже завершена — почни нове калібрування")
    if _is_adaptive(session):
        session.prompt_version = PROMPT_VERSION
    session.status = CalibrationSession.Status.IN_PROGRESS
    session.step = 1
    session.answers = []
    session.questions = []
    session.result = None
    session.completed_at = None
    session.ai_model = ""
    session.save(
        update_fields=[
            "status",
            "step",
            "answers",
            "questions",
            "result",
            "completed_at",
            "ai_model",
            "prompt_version",
        ]
    )
    return session


# --- Кроки -------------------------------------------------------------------


def _answers_by_step(session: CalibrationSession) -> dict[int, list[str]]:
    result: dict[int, list[str]] = {}
    for entry in session.answers or []:
        try:
            step = int(entry.get("step"))
        except (TypeError, ValueError):
            continue
        result[step] = [str(item or "") for item in entry.get("answers") or []]
    return result


def _is_adaptive(session):
    return session.prompt_version == PROMPT_VERSION or any("band" in item for item in session.questions)


def _revision(session):
    state = json.dumps([str(session.pk), session.status, session.step, session.answers, session.questions], sort_keys=True)
    return salted_hmac("calibration-revision", state, algorithm="sha256").hexdigest()


def _append_question(session: CalibrationSession, entries: list[dict]) -> None:
    step = entries[0]["step"] if entries else None
    session.questions = [
        item for item in (session.questions or []) if item.get("step") != step
    ] + entries


def _prepare_step2(session: CalibrationSession) -> None:
    answers = _answers_by_step(session)
    known_text = "\n".join(text for text in answers.get(1, []) if text.strip())

    if not known_text.strip():
        # Нічого не назвав — не палимо AI-виклик, беремо статичний банк.
        phrases, model = fallback_phrases(session.user.target_lang), ""
    else:
        phrases, model = ai_calibration.generate_phrases(
            target_lang=session.user.target_lang,
            native_lang=session.user.native_lang,
            explanation_lang=teaching_language(session.user.native_lang),
            script_literacy=session.user.script_literacy,
            known_text=known_text,
        )
        if model:
            session.ai_model = model

    _append_question(
        session,
        [{"step": 2, **phrase} for phrase in phrases],
    )


def _prepare_step3(session: CalibrationSession) -> None:
    source = step3_source(session.user.target_lang)
    _append_question(
        session,
        [
            {
                "step": 3,
                "text": source.get("text", ""),
                "translation": source.get("translation", ""),
            }
        ],
    )


def submit_answers(
    session: CalibrationSession, answers: list, expected_step=None, *, revise=False, revision=None,
) -> CalibrationSession:
    step = expected_step or session.step
    adaptive = _is_adaptive(session)
    expected = 1 if adaptive else STEP_FIELDS.get(step)
    if expected is None:
        raise CalibrationError("Запитання вже змінилося.", status=409, code="calibration_step_changed")
    if not isinstance(answers, list) or len(answers) != expected:
        raise CalibrationError(f"Потрібно відповідей: {expected}")

    cleaned = []
    for raw in answers:
        text = str(raw or "").strip()
        if len(text) > MAX_ANSWER_LENGTH:
            raise CalibrationError(
                f"Відповідь задовга (максимум {MAX_ANSWER_LENGTH} символів)"
            )
        cleaned.append(text)

    saved = _answers_by_step(session)
    in_progress = session.status == CalibrationSession.Status.IN_PROGRESS
    if revision is not None and revision != _revision(session):
        raise CalibrationError("Запитання вже змінилося.", status=409, code="calibration_step_changed")
    if revise:
        if not revision or not in_progress or step >= session.step or step not in saved:
            raise CalibrationError("Запитання вже змінилося.", status=409, code="calibration_step_changed")
        if saved[step] == cleaned:
            return session
    elif expected_step is not None and (step != session.step or not in_progress):
        if saved.get(step) == cleaned:
            return session
        raise CalibrationError("Запитання вже змінилося.", status=409, code="calibration_step_changed")

    if not in_progress:
        raise CalibrationError("Сесія вже завершена")
    if adaptive:
        return _submit_adaptive(session, step, cleaned)

    previous_step, previous_answers, previous_questions = session.step, session.answers, session.questions
    active = CalibrationSession.objects.filter(
        pk=session.pk, prompt_version=session.prompt_version,
        step=previous_step, status=CalibrationSession.Status.IN_PROGRESS,
        answers=previous_answers, questions=previous_questions,
    )
    session.answers = [
        entry for entry in (session.answers or []) if entry.get("step", 0) < step
    ] + [{"step": step, "answers": cleaned}]
    session.questions = [item for item in (session.questions or []) if item.get("step", 0) <= step]

    if step < LEGACY_TOTAL_STEPS:
        session.step = step + 1
        if session.step == 2:
            _prepare_step2(session)
        elif session.step == 3:
            _prepare_step3(session)
        updated = active.update(
            answers=session.answers, step=session.step,
            questions=session.questions, ai_model=session.ai_model,
        )
        if not updated:
            raise CalibrationError("Запитання вже змінилося.", status=409, code="calibration_step_changed")
        return session

    try:
        result, model = _legacy_result(session)
    except ai_client.AIError:
        logger.warning("Calibration evaluation failed for session %s", session.id)
        if not active.update(status=CalibrationSession.Status.FAILED):
            raise CalibrationError("Запитання вже змінилося.", status=409, code="calibration_step_changed") from None
        raise
    with transaction.atomic():
        current = active.select_for_update().first()
        if not current:
            raise CalibrationError("Запитання вже змінилося.", status=409, code="calibration_step_changed")
        current.answers = session.answers
        current.save(update_fields=["answers"])
        _persist_result(current, result, model)
    return current


def _submit_adaptive(session, step, cleaned):
    entry = {"step": step, "answers": cleaned}
    questions = [question for question in session.questions if question["step"] <= step]
    if step > 1:
        entry["correct"] = adaptive_calibration.grade(session.user, questions[-1], cleaned[0])
    answers = [item for item in session.answers if item["step"] < step] + [entry]
    if step < adaptive_calibration.TOTAL_STEPS:
        questions.append(adaptive_calibration.next_question(questions, step + 1, entry.get("correct"), session.user))
        final = None
    else:
        final = _adaptive_result(session.user, answers, questions)

    with transaction.atomic():
        current = CalibrationSession.objects.select_for_update().get(pk=session.pk)
        if _revision(current) != _revision(session):
            if _answers_by_step(current).get(step) == cleaned:
                return current
            raise CalibrationError("Запитання вже змінилося.", status=409, code="calibration_step_changed")

        current.answers = answers
        current.questions = questions
        if final is None:
            current.step = step + 1
            current.save(update_fields=["answers", "questions", "step"])
        else:
            current.save(update_fields=["answers"])
            _persist_result(current, *final)
    return current


def _adaptive_result(user, answers, questions):
    transcript = [
        {"band": question["band"], "direction": question["direction"], "correct": entry["correct"]}
        for question, entry in zip(questions, answers[1:], strict=True)
    ]
    level = adaptive_calibration.placement_level(transcript)
    language = teaching_language(user.native_lang)
    result = _local_result(language)
    result.update(cefr_level=level, probes=transcript)
    if not any(any(entry["answers"]) for entry in answers):
        return result, ""

    copy = calibration_copy(language)
    result["placement_notes"] = ""
    result["starting_focus"] = copy["adaptive_focus"][level[:2]]
    result["recommended_topic"] = copy["adaptive_topic"][level[:2]]
    words = _self_reported_words(answers[0]["answers"], user.target_lang)
    result["known_words"] = list(words.values())
    if not words:
        return result, ""
    try:
        raw, model = ai_calibration.evaluate(
            answers_by_step={1: [word["word_target"] for word in words.values()]}, phrases=[], source=None,
            target_lang=user.target_lang, native_lang=user.native_lang,
            explanation_lang=language, script_literacy=user.script_literacy,
            placement=level, transcript=transcript,
        )
    except ai_client.AIError:
        logger.warning("Adaptive calibration recommendations unavailable")
        return result, ""

    enriched = _normalize_result(raw, language, defaults=result)
    for word in enriched["known_words"]:
        original = words.get(normalize_word(word["word_target"]))
        if original:
            original.update(word_native=word["word_native"], transliteration=word["transliteration"])
    for field in ("starting_focus", "recommended_topic", "placement_notes"):
        result[field] = enriched[field]
    return result, model


def _self_reported_words(answers, target_lang):
    words = {}
    for answer in answers:
        for part in re.split(r"[,;.!?\n]+", answer):
            text = " ".join(part.split())
            key = normalize_word(text)
            if not key or key in words or len(text) > 200:
                continue
            if not uses_teaching_script(text, target_lang) or any(is_romanized(char) for char in text):
                continue
            words[key] = {"word_target": text, "word_native": "", "transliteration": ""}
            if len(words) == MAX_KNOWN_WORDS:
                return words
    return words


def _local_result(language) -> dict:
    copy = calibration_copy(language)
    return {
        "cefr_level": "A0.0",
        "known_words": [],
        "starting_focus": copy["starting_focus"],
        "recommended_topic": copy["recommended_topic"],
        "placement_notes": copy["placement_notes"],
    }


def _normalize_result(raw: dict, language, defaults=None) -> dict:
    words = []
    seen = set()
    for item in raw.get("known_words") or []:
        if not isinstance(item, dict):
            continue
        word_target = str(item.get("word_target") or "").strip()[:200]
        key = normalize_word(word_target)
        if not key or key in seen:
            continue
        seen.add(key)
        words.append(
            {
                "word_target": word_target,
                "word_native": str(item.get("word_native") or "").strip()[:200],
                "transliteration": str(item.get("transliteration") or "").strip()[:200],
            }
        )
        if len(words) == MAX_KNOWN_WORDS:
            break

    defaults = defaults or calibration_copy(language)

    def localized_field(key, default):
        text = str(raw.get(key) or "").strip()
        return text if uses_teaching_script(text, language) else default

    return {
        "cefr_level": clamp_level(
            str(raw.get("cefr_level") or ""), maximum=MAX_CALIBRATION_LEVEL
        ),
        "known_words": words,
        "starting_focus": localized_field("starting_focus", defaults["starting_focus"]),
        "recommended_topic": localized_field("recommended_topic", defaults["recommended_topic"]),
        "placement_notes": localized_field("placement_notes", ""),
    }


def _upsert_known_word(user, word: dict) -> None:
    key = normalize_word(word["word_target"])
    if not key:
        return
    existing = Vocabulary.objects.filter(user=user, word_key=key).first()
    if existing is None:
        Vocabulary.objects.create(
            user=user,
            word_target=word["word_target"],
            word_native=word["word_native"],
            transliteration=word["transliteration"],
            status=Vocabulary.Status.KNOWN,
            source=Vocabulary.Source.CALIBRATION,
        )
        return
    # Не перезаписуємо активні/засвоєні слова — лише доповнюємо порожні поля.
    if existing.status == Vocabulary.Status.KNOWN:
        changed = []
        if not existing.word_native and word["word_native"]:
            existing.word_native = word["word_native"]
            changed.append("word_native")
        if not existing.transliteration and word["transliteration"]:
            existing.transliteration = word["transliteration"]
            changed.append("transliteration")
        if changed:
            existing.save(update_fields=changed)


@transaction.atomic
def _persist_result(session: CalibrationSession, result: dict, ai_model: str) -> None:
    user = session.user
    now = timezone.now()

    user.cefr_level = result["cefr_level"]
    user.starting_focus = result["starting_focus"]
    user.recommended_topic = result["recommended_topic"]
    user.is_calibrated = True
    user.level_updated_at = now
    user.save(
        update_fields=[
            "cefr_level",
            "starting_focus",
            "recommended_topic",
            "is_calibrated",
            "level_updated_at",
        ]
    )

    for word in result["known_words"]:
        _upsert_known_word(user, word)

    session.status = CalibrationSession.Status.COMPLETED
    session.result = result
    session.completed_at = now
    if ai_model:
        session.ai_model = ai_model
    session.save(
        update_fields=["status", "result", "completed_at", "ai_model"],
    )


def _legacy_result(session: CalibrationSession) -> tuple[dict, str]:
    answers = _answers_by_step(session)
    has_answers = any(
        text.strip() for step_answers in answers.values() for text in step_answers
    )
    phrases = [
        item for item in (session.questions or []) if item.get("step") == 2
    ]
    source = next(
        (item for item in (session.questions or []) if item.get("step") == 3), None
    )

    language = teaching_language(session.user.native_lang)
    if not has_answers:
        return _local_result(language), ""

    raw, model = ai_calibration.evaluate(
        answers_by_step=answers,
        phrases=phrases,
        source=source,
        target_lang=session.user.target_lang,
        native_lang=session.user.native_lang,
        explanation_lang=language,
        script_literacy=session.user.script_literacy,
    )
    return _normalize_result(raw, language), model


# --- Серіалізація для клієнта ------------------------------------------------


def _question_payload(session, step, adaptive, copy):
    phrases = []
    source = None
    prompt = None

    if adaptive and step is not None:
        prompt = {"title": f"{copy['step']} {step}", "text": copy["prompts"][0], "fields": 1}
        if step > 1:
            question = next(item for item in session.questions if item["step"] == step)
            direction = question["direction"]
            reading = direction == "translate_to_native"
            prompt.update(
                direction=direction,
                text=copy["read_prompt"] if reading else copy["write_prompt"],
                difficulty=adaptive_calibration.BANDS[question["band"]],
            )
            if reading:
                phrases = [{"text": question["text"]}]
                if session.user.script_literacy != "fluent":
                    phrases[0]["transliteration"] = question["transliteration"]
            else:
                source = {"text": question["text"]}
    elif step is not None:
        prompt = {
            "title": f"{copy['step']} {step}",
            "text": copy["prompts"][step - 1],
            "fields": STEP_FIELDS[step],
        }
        if step == 2:
            phrases = [
                {
                    "text": item.get("text", ""),
                    "translation": item.get("translation", ""),
                    "transliteration": item.get("transliteration", ""),
                }
                for item in (session.questions or []) if item.get("step") == 2
            ]
        elif step == 3:
            entry = next((item for item in session.questions if item.get("step") == 3), None)
            if entry:
                source = {"text": entry.get("text", ""), "hint": entry.get("translation", "")}

    return {"prompt": prompt, "phrases": phrases, "source": source}


def session_payload(session: CalibrationSession) -> dict:
    in_progress = session.status == CalibrationSession.Status.IN_PROGRESS
    step = session.step if in_progress else None
    adaptive = _is_adaptive(session)
    total = adaptive_calibration.TOTAL_STEPS if adaptive else LEGACY_TOTAL_STEPS
    copy = calibration_copy(session.user.native_lang)
    review = [
        {"step": number, "answers": answers, **_question_payload(session, number, adaptive, copy)}
        for number, answers in sorted(_answers_by_step(session).items()) if step is not None and number < step
    ]
    return {
        "id": str(session.id),
        "status": session.status,
        "step": session.step,
        "adaptive": adaptive,
        "progress": {"current": session.step, "total": total},
        "intro": copy["intro"],
        **_question_payload(session, step, adaptive, copy),
        "review": review,
        "revision": _revision(session),
        "result": session.result,
    }
