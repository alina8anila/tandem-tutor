"""Генерація уроку, збереження контенту й перевірка вправ."""

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.db import close_old_connections, transaction
from django.db.models import Q
from django.utils import timezone
from pydantic import ValidationError

from tutor.models import (
    DrillAttempt,
    Lesson,
    LessonParticipant,
    Room,
    Vocabulary,
    normalize_word,
)
from tutor.services import checks
from tutor.services.ai import client as ai_client
from tutor.services.ai import lessons as ai_lessons
from tutor.services.ai.schemas import UserLesson
from tutor.services.languages import teaching_language, uses_teaching_script as _uses_teaching_script
from tutor.services.level import parse_level

logger = logging.getLogger(__name__)

PROMPT_VERSION = "lesson-v5"
SCHEMA_VERSION = "7"

GENERATING_TIMEOUT = timedelta(minutes=10)
ABANDON_AFTER = timedelta(days=7)

MIN_MINUTES = 7
MAX_MINUTES = 10

MAX_ANSWER_LENGTH = 500
MAX_KNOWN_WORDS = 40
MAX_RECENT_TOPICS = 10
MAX_EXAMPLES = 3
DRILL_TYPES = ("translate_to_target", "fill_gap", "translate_to_native")
MIN_ACCEPTED = 2
MAX_ACCEPTED = 4

_generation_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lesson")


class LessonError(Exception):
    def __init__(self, detail: str, status: int = 400, code: str = "lesson_error"):
        super().__init__(detail)
        self.detail = detail
        self.status = status
        self.code = code


class LessonContentError(Exception):
    """AI повернув контент, що не проходить валідацію."""

    def __init__(self, issues: list[str]):
        super().__init__("; ".join(issues))
        self.issues = issues


# --- Рівень і ліміти ---------------------------------------------------------


def word_count_for_level(level: str) -> int:
    ordinal = parse_level(level)
    if ordinal is None:
        return 4
    if ordinal < parse_level("A2.0"):
        return 4
    if ordinal < parse_level("B1.0"):
        return 5
    return 6


# --- Пошук і прибирання ------------------------------------------------------


def _members(room):
    return list(room.members.order_by("date_joined", "id"))


def _participant(lesson, user):
    return lesson.participants.filter(user=user).first()


def cleanup_stale(room) -> None:
    """Ліниве прибирання завислих уроків (без cron)."""
    now = timezone.now()
    lessons = Lesson.objects.filter(room=room, solo_user__isnull=True)
    lessons.filter(
        status=Lesson.Status.GENERATING,
        created_at__lt=now - GENERATING_TIMEOUT,
    ).update(status=Lesson.Status.FAILED, error_code="generation_timeout")

    lessons.filter(
        status__in=[Lesson.Status.READY, Lesson.Status.ACTIVE],
        created_at__lt=now - ABANDON_AFTER,
    ).exclude(participants__attempts__isnull=False).update(status=Lesson.Status.ABANDONED)


def _visible_lessons(user):
    if user.room_id is None:
        return Lesson.objects.none()
    return (
        Lesson.objects.filter(room_id=user.room_id, solo_user__isnull=True)
        .filter(Q(participants__user=user) | Q(participants__isnull=True))
        .distinct()
    )


def current_for(user):
    if user.room_id is None:
        return None
    cleanup_stale(user.room)
    return (
        _visible_lessons(user)
        .exclude(status__in=[Lesson.Status.ABANDONED, Lesson.Status.COMPLETED])
        .order_by("-created_at", "-id")
        .first()
    )


def get_lesson(user, lesson_id):
    lesson = _visible_lessons(user).filter(pk=lesson_id).first()
    if lesson is None:
        raise LessonError("Урок не знайдено", status=404)
    return lesson


# --- Допоміжні структури -----------------------------------------------------


def _learner(user) -> dict:
    return {
        "id": str(user.pk),
        "target_lang": user.target_lang,
        "native_lang": user.native_lang,
        "explanation_lang": user.explanation_lang,
        "script_literacy": user.script_literacy,
        "cefr_level": user.cefr_level,
        "starting_focus": user.starting_focus,
        "recommended_topic": user.recommended_topic,
    }


def _known_words(user) -> list[str]:
    return list(
        Vocabulary.objects.filter(
            user=user,
            status__in=[Vocabulary.Status.KNOWN, Vocabulary.Status.LEARNED],
        )
        .values_list("word_target", flat=True)[:MAX_KNOWN_WORDS]
    )


def _recent_topics(lesson) -> list[str]:
    return list(
        Lesson.objects.filter(room_id=lesson.room_id)
        .filter(solo_user__isnull=True)
        .exclude(pk=lesson.pk)
        .exclude(topic="")
        .order_by("-created_at")
        .values_list("topic", flat=True)[:MAX_RECENT_TOPICS]
    )


# --- Валідація контенту ------------------------------------------------------


def _grammar_issues(grammar, script_literacy, language):
    issues = []
    explanation = grammar["explanation"]
    sentences = re.split(r"(?<=[.!?…])\s+", explanation)
    if not grammar["title"] or not 4 <= len(sentences) <= 7 or not 40 <= len(explanation.split()) <= 160:
        issues.append("Потрібні назва моделі й пояснення з 4–7 речень, 40–160 слів")
    if not 1 <= len(grammar["ideas"]) <= 3 or not all(1 <= len(idea.split()) <= 25 for idea in grammar["ideas"]):
        issues.append("grammar.ideas має містити 1–3 короткі ідеї")
    if len(grammar["examples"]) != MAX_EXAMPLES:
        issues.append("Потрібно рівно 3 приклади")
    if not 1 <= len(grammar["common_mistakes"]) <= 2 or not all(1 <= len(mistake.split()) <= 25 for mistake in grammar["common_mistakes"]):
        issues.append("Потрібні 1–2 типові помилки")
    for example in grammar["examples"]:
        if not example["target"] or not example["native"]:
            issues.append("Кожен приклад має містити текст і переклад")
        if not 3 <= len(example.get("note", "").split()) <= 35:
            issues.append("Додай до кожного прикладу короткий граматичний коментар (3–35 слів)")
        if script_literacy == "none" and not example["transliteration"]:
            issues.append("Прикладам потрібна транслітерація")
    teaching_text = [
        grammar["title"], grammar["explanation"], *grammar["ideas"], *grammar["common_mistakes"],
        *(example["native"] for example in grammar["examples"]),
        *(example["note"] for example in grammar["examples"]),
    ]
    if any(not _uses_teaching_script(text, language) for text in teaching_text):
        issues.append(f"Граматика, опорні правила, типові помилки, переклади прикладів і коментарі мають бути рідною мовою учня ({language})")
    return issues


def _drill_teaching_issues(drills, language):
    if any(
        not _uses_teaching_script(drill[field], language)
        for drill in drills for field in ("hint", "explanation")
    ):
        return [f"Підказка й пояснення кожної вправи мають бути мовою учня ({language})"]
    return []


def validate_user_lesson(data, learner, word_count, known_words):
    issues = []
    level = learner["cefr_level"]
    ordinal = parse_level(level)
    requires_translit = learner["script_literacy"] in {"none", "some"}
    if data["cefr_level"] != level:
        issues.append(f"cefr_level має бути {level}")
    minutes = data["estimated_minutes"]
    if type(minutes) is not int or not MIN_MINUTES <= minutes <= MAX_MINUTES:
        issues.append("estimated_minutes має бути цілим числом від 7 до 10")
    if not all(1 <= len(data[field].split()) <= 8 for field in ("topic_target", "topic_native")):
        issues.append("Потрібні обидві назви теми до 8 слів")
    if not 1 <= len(data["goal"].split()) <= 25:
        issues.append("Потрібна ціль уроку до 25 слів")

    grammar = data["grammar"]
    language = teaching_language(learner.get("native_lang"))
    issues.extend(_grammar_issues(grammar, learner["script_literacy"], language))

    words = data["vocabulary"]
    keys = {normalize_word(word["target"]) for word in words}
    if len(words) != word_count or len(keys) != word_count:
        issues.append(f"Потрібно рівно {word_count} різних нових слів")
    known_keys = set(map(normalize_word, known_words))
    if keys & known_keys:
        issues.append("Замінити відомі слова новими")
    for word in words:
        if not all(word[field] for field in ("target", "native", "example_target", "example_native")):
            issues.append("Кожному слову потрібні переклад і двомовний приклад")
        if max(map(len, (word["target"], word["native"], word["transliteration"]))) > 200:
            issues.append("Словникові поля обмежені 200 символами")
        if requires_translit and not word["transliteration"]:
            issues.append("Кожному новому слову потрібна транслітерація")
        if learner["script_literacy"] == "none" and not word["example_transliteration"]:
            issues.append("Прикладам до слів потрібна транслітерація")

    drills = data["drills"]
    issues.extend(_drill_teaching_issues(drills, language))
    if [drill["type"] for drill in drills] != list(DRILL_TYPES):
        issues.append("Потрібні 3 вправи в порядку translate_to_target, fill_gap, translate_to_native")
    for index, drill in enumerate(drills, start=1):
        if drill["id"] != f"d{index}" or not all(
            drill[field] for field in ("prompt", "hint", "explanation", "vocab_refs")
        ):
            issues.append(f"d{index}: потрібні коректний id, завдання, підказка, пояснення й посилання на слова")
        if not {normalize_word(word) for word in drill["vocab_refs"]} <= keys | known_keys:
            issues.append(f"d{index}: vocab_refs мають посилатися на слова уроку або відомі слова")
        answers = drill["accepted_answers"]
        if not MIN_ACCEPTED <= len(answers) <= MAX_ACCEPTED or not all(answers):
            issues.append(f"d{index}: потрібно 2–4 непорожні відповіді")
        answer_lang = learner["native_lang"] if drill["type"] == "translate_to_native" else learner["target_lang"]
        if any(not _uses_teaching_script(answer, answer_lang) for answer in answers):
            issues.append(f"d{index}: accepted_answers мають бути в оригінальному письмі ({answer_lang})")
        romanized = drill["accepted_transliterations"]
        if not 1 <= len(romanized) <= MAX_ACCEPTED or not all(map(checks.is_romanized, romanized)):
            issues.append(f"d{index}: accepted_transliterations має містити 1–4 відповіді латиницею")
        if learner["script_literacy"] == "none" and drill["type"] != "translate_to_target":
            if not drill["transliteration"]:
                issues.append(f"d{index}: додай транслітерацію цільового тексту завдання")

    if not all(data["live_mission"].values()):
        issues.append("Потрібна повна двомовна місія з контекстом і підказкою")

    target_texts = [example["target"] for example in grammar["examples"]]
    target_texts += [word["example_target"] for word in words]
    max_words, max_sentences = 28, 2
    if ordinal is None or ordinal < parse_level("A2.0"):
        max_words, max_sentences = 8, 1
    elif ordinal < parse_level("B1.0"):
        max_words, max_sentences = 14, 1
    if any(
        len(value.split()) > max_words or len(re.split(r"(?<=[.!?…])\s+", value)) > max_sentences
        for value in target_texts
    ):
        issues.append(f"Цільові приклади для {level}: до {max_words} слів і {max_sentences} речень")
    return list(dict.fromkeys(issues))


def _generate_one(*, learner, known_words, **context):
    word_count = word_count_for_level(learner["cefr_level"])
    issues = []
    for _ in range(2):
        try:
            raw, model = ai_lessons.generate_user_lesson(
                learner=learner, known_words=known_words, word_count=word_count,
                correction="; ".join(issues), **context,
            )
            data = UserLesson.model_validate(raw).model_dump()
            issues = validate_user_lesson(data, learner, word_count, known_words)
        except (ai_client.AIContentError, ValidationError) as exc:
            issues = [str(exc) if isinstance(exc, ai_client.AIContentError) else ai_client.validation_message(exc)]
        if not issues:
            data["estimated_minutes"] = max(MIN_MINUTES, min(MAX_MINUTES, data["estimated_minutes"]))
            return data, model
    raise LessonContentError(issues)


def _save_vocabulary(user, words: list[dict]) -> None:
    now = timezone.now()
    payload = []
    seen = set()
    for word in words:
        target = str(word.get("target") or "").strip()
        key = normalize_word(target)
        if not key or key in seen:
            continue
        seen.add(key)
        payload.append(
            Vocabulary(
                user=user,
                word_target=target,
                word_key=key,
                word_native=str(word.get("native") or "").strip()[:200],
                transliteration=str(word.get("transliteration") or "").strip()[:200],
                status=Vocabulary.Status.LEARNING,
                source=Vocabulary.Source.LESSON,
                last_practiced=now,
            )
        )
    if payload:
        Vocabulary.objects.bulk_create(payload, ignore_conflicts=True)


def _build(lesson_id, member_ids):
    lesson = Lesson.objects.select_related("room").get(pk=lesson_id)
    if lesson.status != Lesson.Status.GENERATING:
        return
    members = list(lesson.room.members.filter(pk__in=member_ids).order_by("id"))
    if lesson.solo_user_id or len(members) != 2:
        raise LessonContentError(["Склад кімнати змінився"])
    learners = [_learner(user) for user in members]
    known_map = {str(user.pk): _known_words(user) for user in members}
    recent = _recent_topics(lesson)

    correction = ""
    for _ in range(2):
        try:
            theme, _ = ai_lessons.generate_theme(
                learners=learners, recent_topics=recent, known_words=known_map,
                correction=correction,
            )
        except ai_client.AIContentError as exc:
            correction = str(exc)
            continue
        topic_uk, topic_ka, mission_context = (
            theme.get(field, "").strip() for field in ("topic_uk", "topic_ka", "mission_context")
        )
        dialogue_steps = [step.strip() for step in theme.get("dialogue_steps", [])]
        if (
            all(1 <= len(topic.split()) <= 8 for topic in (topic_uk, topic_ka))
            and mission_context
            and len(dialogue_steps) == 3
            and all(3 <= len(step.split()) <= 25 for step in dialogue_steps)
        ):
            break
        correction = "Потрібні назви теми до 8 слів, контекст місії та три кроки діалогу по 3–25 слів"
    else:
        raise LessonContentError([correction])

    def run(learner):
        is_uk = learner["target_lang"] == "uk"
        return _generate_one(
            learner=learner,
            topic_target=topic_uk if is_uk else topic_ka,
            topic_native=topic_ka if is_uk else topic_uk,
            mission_context=mission_context,
            dialogue_steps=dialogue_steps,
            known_words=known_map[learner["id"]],
            recent_topics=recent,
        )

    with ThreadPoolExecutor(max_workers=len(members)) as pool:
        results = list(pool.map(run, learners))

    with transaction.atomic():
        updated = Lesson.objects.filter(pk=lesson_id, status=Lesson.Status.GENERATING).update(
            topic=topic_uk,
            shared_json={
                "topic": {"uk": topic_uk, "ka": topic_ka},
                "mission_context": mission_context,
                "dialogue_steps": dialogue_steps,
            },
            ai_model=results[0][1],
            status=Lesson.Status.READY,
            ready_at=timezone.now(),
        )
        if updated:
            for user, (data, _) in zip(members, results):
                LessonParticipant.objects.create(
                    lesson=lesson, user=user, level_before=data["cefr_level"], lesson_json=data,
                )
                _save_vocabulary(user, data["vocabulary"])


def _run_generation(lesson_id, member_ids):
    close_old_connections()
    try:
        _build(lesson_id, member_ids)
    except LessonContentError as exc:
        logger.warning("Lesson %s validation failed: %s", lesson_id, exc)
        _fail_generation(lesson_id, "content_invalid")
    except ai_client.AIError:
        _fail_generation(lesson_id, "ai_failed")
    except Exception:
        logger.exception("Lesson %s generation failed", lesson_id)
        _fail_generation(lesson_id, "generation_failed")
    finally:
        close_old_connections()


def _fail_generation(lesson_id, code):
    Lesson.objects.filter(pk=lesson_id, status=Lesson.Status.GENERATING).update(
        status=Lesson.Status.FAILED, error_code=code,
    )


def _enqueue_generation(lesson_id, member_ids):
    _generation_pool.submit(_run_generation, lesson_id, member_ids)


def generate(user):
    """Зарезервувати урок і запустити генерацію після коміту."""
    if user.room_id is None:
        raise LessonError("Спочатку створи кімнату", code="room_required")
    if not user.is_calibrated:
        raise LessonError("Спочатку пройди калібрування", code="calibration_required")

    with transaction.atomic():
        room = Room.objects.select_for_update().get(pk=user.room_id)
        members = _members(room)
        if len(members) != 2:
            raise LessonError(
                "Запроси партнера до кімнати, щоб почати спільний урок.",
                status=409, code="partner_required",
            )
        if any(not member.is_calibrated for member in members):
            raise LessonError(
                "Партнер ще не пройшов калібрування. Спільний урок буде доступний після цього.",
                status=409, code="partner_not_calibrated",
            )
        cleanup_stale(room)
        lesson, created = Lesson.objects.get_or_create(
            room=room, solo_user=None, status__in=Lesson.ACTIVE_STATUSES,
            defaults={"status": Lesson.Status.GENERATING, "prompt_version": PROMPT_VERSION,
                      "schema_version": SCHEMA_VERSION},
        )
        if created:
            member_ids = tuple(member.pk for member in members)
            transaction.on_commit(lambda: _enqueue_generation(lesson.pk, member_ids))
    return lesson, created


# --- Перевірка вправи --------------------------------------------------------


def _progress(participant, drills: list[dict]) -> tuple[dict, dict]:
    by_id = {drill["id"]: drill for drill in drills}
    attempts = participant.attempts.filter(practice_round=participant.practice_round).order_by("created_at", "pk")
    latest = {}
    first = {}
    correct = set()
    for attempt in attempts:
        drill = by_id.get(attempt.drill_id)
        if drill is None:
            continue
        language = checks.expected_language(participant.user, drill)
        points = checks.answer_points(attempt.is_correct, attempt.answer, language)
        first.setdefault(attempt.drill_id, points)
        latest[attempt.drill_id] = {
            "is_correct": attempt.is_correct,
            "feedback": attempt.feedback,
            "explanation": drill.get("explanation", ""),
            "checked_by": attempt.checked_by,
            "corrected_version": attempt.corrected_version,
            "answer": attempt.answer,
            "points": points,
            "first_correct": first[attempt.drill_id] > 0,
        }
        if attempt.is_correct:
            correct.add(attempt.drill_id)
    return {
        "answered": len(latest),
        "correct": len(correct),
        "total": len(by_id),
        "first_correct": sum(points > 0 for points in first.values()),
        "first_points": sum(first.values()),
    }, latest


def _require_practice_round(participant, practice_round):
    if participant.practice_round != practice_round:
        raise LessonError("Проходження змінилося. Онови урок.", status=409, code="practice_round_changed")


def restart_practice(user, lesson_id, practice_round):
    lesson = get_lesson(user, lesson_id)
    with transaction.atomic():
        lesson = Lesson.objects.select_for_update().get(pk=lesson.pk, room_id=user.room_id)
        if lesson.status not in (Lesson.Status.READY, Lesson.Status.ACTIVE):
            raise LessonError("Урок недоступний", status=409, code="lesson_not_ready")
        participant = lesson.participants.select_for_update().get(user=user)
        if participant.practice_round == practice_round + 1:
            return lesson
        _require_practice_round(participant, practice_round)
        drills = participant.lesson_json.get("drills", [])
        progress, _ = _progress(participant, drills)
        if not drills or progress["answered"] != progress["total"]:
            raise LessonError("Спочатку пройди всі вправи.", status=409, code="practice_not_finished")
        participant.practice_round += 1
        participant.save(update_fields=["practice_round"])
    return lesson


def answer_drill(user, lesson_id, drill_id: str, answer: str, practice_round=1) -> dict:
    lesson = get_lesson(user, lesson_id)
    if lesson.status not in (Lesson.Status.READY, Lesson.Status.ACTIVE):
        raise LessonError(
            "Урок ще не готовий. Спробуй за мить.",
            status=409,
            code="lesson_not_ready",
        )

    participant = _participant(lesson, user)
    _require_practice_round(participant, practice_round)
    drills = list((participant.lesson_json or {}).get("drills") or [])
    drill = next((item for item in drills if item.get("id") == drill_id), None)
    if drill is None:
        raise LessonError("Вправу не знайдено", status=404, code="drill_not_found")

    cleaned = str(answer or "").strip()
    if not cleaned:
        raise LessonError("Відповідь порожня", code="answer_empty")
    if len(cleaned) > MAX_ANSWER_LENGTH:
        raise LessonError(f"Відповідь задовга (максимум {MAX_ANSWER_LENGTH})")

    verdict = checks.check_answer(participant, drill, cleaned)

    with transaction.atomic():
        lesson = Lesson.objects.select_for_update().get(pk=lesson.pk, room_id=user.room_id)
        if lesson.status not in (Lesson.Status.READY, Lesson.Status.ACTIVE):
            raise LessonError("Урок недоступний", status=409, code="lesson_not_ready")
        participant = lesson.participants.select_for_update().get(user=user)
        _require_practice_round(participant, practice_round)
        DrillAttempt.objects.create(
            participant=participant,
            practice_round=practice_round,
            drill_id=drill_id,
            answer=cleaned,
            is_correct=verdict["is_correct"],
            feedback=verdict["feedback"][:2000],
            verdict_key=verdict.get("cache_key", ""),
            corrected_version=verdict["corrected_version"][:500],
            checked_by=(
                DrillAttempt.CheckedBy.AI
                if verdict["checked_by"] == "ai"
                else DrillAttempt.CheckedBy.LOCAL
            ),
        )
        if lesson.status == Lesson.Status.READY:
            lesson.status = Lesson.Status.ACTIVE
            lesson.save(update_fields=["status"])

        progress, summary = _progress(participant, drills)
        if (
            participant.training_completed_at is None
            and progress["total"] > 0
            and progress["answered"] == progress["total"]
        ):
            participant.training_completed_at = timezone.now()
            participant.save(update_fields=["training_completed_at"])

    return {
        "is_correct": verdict["is_correct"],
        "points": checks.answer_points(verdict["is_correct"], cleaned, checks.expected_language(user, drill)),
        "practice_round": practice_round,
        "feedback": verdict["feedback"],
        "explanation": drill.get("explanation", ""),
        "corrected_version": verdict["corrected_version"],
        "checked_by": verdict["checked_by"],
        "progress": progress,
        "attempts": summary,
        "training_completed": progress["answered"] == progress["total"],
    }


# --- Серіалізація для клієнта ------------------------------------------------


def _drills_for_client(drills: list[dict]) -> list[dict]:
    return [
        {
            "id": str(drill.get("id") or ""),
            "type": str(drill.get("type") or ""),
            "prompt": str(drill.get("prompt") or ""),
            "hint": str(drill.get("hint") or ""),
            "transliteration": str(drill.get("transliteration") or ""),
        }
        for drill in drills
        if drill.get("id")
    ]


def lesson_payload(lesson: Lesson, user) -> dict:
    if lesson.status in (Lesson.Status.GENERATING, Lesson.Status.FAILED, Lesson.Status.ABANDONED):
        return {
            "id": str(lesson.id),
            "status": lesson.status,
            "is_solo": False,
            "error_code": lesson.error_code,
            "poll_after_ms": 3000 if lesson.status == Lesson.Status.GENERATING else None,
        }

    participant = _participant(lesson, user)
    if participant is None:
        raise LessonError("Урок не знайдено", status=404)

    content = participant.lesson_json or {}
    drills = list(content.get("drills") or [])
    progress, attempts = _progress(participant, drills)

    partners = [
        part
        for part in lesson.participants.select_related("user").all()
        if part.user_id != user.pk
    ]
    partner = None
    if partners:
        other = partners[0].user
        partner = {
            "id": str(other.pk),
            "name": other.display_name or other.username,
            "is_ready": partners[0].is_ready,
            "training_completed": partners[0].training_completed_at is not None,
        }

    return {
        "id": str(lesson.id),
        "status": lesson.status,
        "topic": {
            "target": content.get("topic_target") or lesson.topic,
            "native": content.get("topic_native") or lesson.topic,
        },
        "goal": content.get("goal") or "",
        "grammar": content.get("grammar") or {},
        "vocabulary": content.get("vocabulary") or [],
        "drills": _drills_for_client(drills),
        "live_mission": {"available": False},
        "estimated_minutes": content.get("estimated_minutes", 8),
        "level_before": participant.level_before,
        "practice_round": participant.practice_round,
        "progress": progress,
        "attempts": attempts,
        "training_completed": bool(drills) and progress["answered"] == progress["total"],
        "is_solo": False,
        "partner": partner,
        "poll_after_ms": 0,
    }
