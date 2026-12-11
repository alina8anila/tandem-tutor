"""Генерація уроку, збереження контенту й перевірка вправ."""

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import close_old_connections, transaction
from django.db.models import F, OuterRef, Q, Subquery
from django.utils import timezone
from pydantic import ValidationError

from tutor.models import (
    CalibrationSession,
    DrillAttempt,
    Lesson,
    LessonParticipant,
    Room,
    Vocabulary,
    normalize_word,
)
from tutor.services import checks, lesson_requests
from tutor.services.ai import client as ai_client
from tutor.services.ai import lessons as ai_lessons
from tutor.services.ai.schemas import UserLesson
from tutor.services.languages import teaching_language, uses_teaching_script as _uses_teaching_script
from tutor.services.level import format_level, parse_level

logger = logging.getLogger(__name__)

PROMPT_VERSION = "lesson-v10"
SCHEMA_VERSION = "9"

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
    timed_out = lessons.filter(
        status=Lesson.Status.GENERATING,
        created_at__lt=now - GENERATING_TIMEOUT,
    )
    if timed_out.exists():
        timed_out.update(status=Lesson.Status.FAILED, error_code="generation_timeout")

    unstarted = lessons.filter(
        status__in=[Lesson.Status.READY, Lesson.Status.ACTIVE],
        created_at__lt=now - ABANDON_AFTER,
    ).exclude(
        Q(participants__attempts__isnull=False) | Q(participants__is_ready=True)
    )
    if unstarted.exists():
        unstarted.update(status=Lesson.Status.ABANDONED)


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
    # Калібрувальні рекомендації даємо лише для найпершого уроку.
    first_lesson = not LessonParticipant.objects.filter(user=user).exists()
    return {
        "id": str(user.pk),
        "target_lang": user.target_lang,
        "native_lang": user.native_lang,
        "explanation_lang": user.explanation_lang,
        "script_literacy": user.script_literacy,
        "cefr_level": user.cefr_level,
        "starting_focus": user.starting_focus if first_lesson else "",
        "recommended_topic": user.recommended_topic if first_lesson else "",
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
    if not grammar["title"] or not 4 <= len(sentences) <= 8 or not 40 <= len(explanation.split()) <= 200:
        issues.append("Потрібні назва моделі й пояснення з 4–8 речень, 40–200 слів")
    if not 1 <= len(grammar["ideas"]) <= 3 or not all(1 <= len(idea.split()) <= 25 for idea in grammar["ideas"]):
        issues.append("grammar.ideas має містити 1–3 короткі ідеї")
    if len(grammar["examples"]) != MAX_EXAMPLES:
        issues.append("Потрібно рівно 3 приклади")
    if not 1 <= len(grammar["common_mistakes"]) <= 2 or not all(1 <= len(mistake.split()) <= 25 for mistake in grammar["common_mistakes"]):
        issues.append("Потрібні 1–2 типові помилки")
    for example in grammar["examples"]:
        if not example["target"] or not example["native"]:
            issues.append("Кожен приклад має містити текст і переклад")
        if not 3 <= len(example.get("note", "").split()) <= 45:
            issues.append("Додай до кожного прикладу короткий граматичний коментар (3–45 слів)")
        if script_literacy == "none" and not example["transliteration"]:
            issues.append("Прикладам потрібна транслітерація")
    teaching_fields = [
        ("title", grammar["title"]),
        ("explanation", explanation),
        *((f"ideas[{i}]", text) for i, text in enumerate(grammar["ideas"])),
        *((f"common_mistakes[{i}]", text) for i, text in enumerate(grammar["common_mistakes"])),
        *((f"examples[{i}].{field}", example[field])
          for i, example in enumerate(grammar["examples"]) for field in ("native", "note")),
    ]
    invalid_fields = [field for field, text in teaching_fields if not _uses_teaching_script(text, language)]
    if invalid_fields:
        issues.append(f"Поля grammar мають бути рідною мовою учня ({language}): {', '.join(invalid_fields)}")
    return issues


def _drill_teaching_issues(drills, language):
    if any(
        not _uses_teaching_script(drill[field], language)
        for drill in drills for field in ("hint", "explanation")
    ):
        return [f"Підказка й пояснення кожної вправи мають бути мовою учня ({language})"]
    return []


def validate_user_lesson(data, learner, word_count, known_words, *, chat_dialogue, advanced_chat):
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
    max_words, max_sentences = 32, 2
    if ordinal is None or ordinal < parse_level("A2.0"):
        max_words, max_sentences = 8, 1
    elif ordinal < parse_level("B1.0"):
        max_words, max_sentences = 18, 2
    if any(
        len(value.split()) > max_words or len(re.split(r"(?<=[.!?…])\s+", value)) > max_sentences
        for value in target_texts
    ):
        issues.append(f"Цільові приклади для {level}: до {max_words} слів і {max_sentences} речень")
    turns = data["chat_turns"]
    if len(turns) != (3 if advanced_chat else 0):
        issues.append(
            "chat_turns: потрібні 3 персональні репліки учня з вищим рівнем"
            if advanced_chat else "chat_turns має бути порожнім"
        )
    elif turns:
        target_language = learner["target_lang"]
        basic_messages = [checks.normalize_answer(turn[target_language], target_language) for turn in chat_dialogue]
        messages = [checks.normalize_answer(turn["target"], target_language) for turn in turns]
        refs = [normalize_word(turn["vocab_ref"]) for turn in turns]
        if len(set(messages)) != 3 or len(set(refs)) != 3:
            issues.append("Потрібні три різні персональні репліки, кожна зі своєю карткою")
        for index, (turn, message, ref) in enumerate(zip(turns, messages, refs), start=1):
            phrase = checks.normalize_answer(turn["vocab_ref"], target_language)
            if (
                not phrase or ref not in keys or f" {phrase} " not in f" {message} "
                or any(f" {phrase} " in f" {basic} " for basic in basic_messages)
            ):
                issues.append(f"chat_turns[{index}]: використай нову фразу з картки, якої немає в базовому діалозі")
            if not (
                1 <= len(turn["target"].split()) <= max_words
                and len(re.split(r"(?<=[.!?…])\s+", turn["target"])) <= max_sentences
                and _uses_teaching_script(turn["target"], target_language)
                and _uses_teaching_script(turn["native"], language)
            ):
                issues.append(f"chat_turns[{index}]: потрібна двомовна репліка до {max_words} слів і {max_sentences} речень")
            if requires_translit and not checks.is_romanized(turn["transliteration"]):
                issues.append(f"chat_turns[{index}]: потрібна транслітерація")
    return list(dict.fromkeys(issues))


def _generate_one(*, learner, known_words, word_count, issues=(), attempts=2, **context):
    for _ in range(attempts):
        try:
            raw, model = ai_lessons.generate_user_lesson(
                learner=learner, known_words=known_words, word_count=word_count,
                correction="; ".join(issues), **context,
            )
            data = UserLesson.model_validate(raw).model_dump()
            issues = validate_user_lesson(
                data, learner, word_count, known_words,
                chat_dialogue=context["chat_dialogue"], advanced_chat=context["advanced_chat"],
            )
        except (ai_client.AIContentError, ValidationError) as exc:
            issues = [str(exc) if isinstance(exc, ai_client.AIContentError) else ai_client.validation_message(exc)]
        if not issues:
            data.update(topic_target=context["topic_target"], topic_native=context["topic_native"])
            data["estimated_minutes"] = max(MIN_MINUTES, min(MAX_MINUTES, data["estimated_minutes"]))
            return data, model
    raise LessonContentError(issues)


def _shared_vocabulary(advanced_words, beginner_words):
    beginner_targets = {normalize_word(word["target"]) for word in beginner_words}
    beginner_translations = {normalize_word(word["native"]) for word in beginner_words}
    return [
        word["target"] for word in advanced_words
        if normalize_word(word["target"]) in beginner_translations
        or normalize_word(word["native"]) in beginner_targets
    ]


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


def _valid_chat_dialogue(turns):
    if len(turns) != 3:
        return False
    for language in ("uk", "ka"):
        lines = [turn[language] for turn in turns]
        if len(set(lines)) != 3 or not all(
            1 <= len(line.split()) <= 10 and _uses_teaching_script(line, language)
            for line in lines
        ):
            return False
        if not all(checks.is_romanized(turn[f"{language}_transliteration"]) for turn in turns):
            return False
    return True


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
    pending = lesson_requests.pending_requests(lesson.room_id)
    pending = lesson_requests.ordered_for_generation(lesson.room_id, pending)
    topic_requests = [{"rank": rank, "topic": item.prompt} for rank, item in enumerate(pending, 1)]

    correction = ""
    for _ in range(2):
        try:
            theme, _ = ai_lessons.generate_theme(
                learners=learners, recent_topics=recent, known_words=known_map,
                correction=correction, topic_requests=topic_requests,
            )
        except ai_client.AIContentError as exc:
            correction = str(exc)
            continue
        topic_uk, topic_ka, mission_context = (
            theme.get(field, "").strip() for field in ("topic_uk", "topic_ka", "mission_context")
        )
        dialogue_steps = [step.strip() for step in theme.get("dialogue_steps", [])]
        chat_dialogue = theme.get("chat_dialogue", [])
        used_request = theme.get("used_request", 0)
        declined_requests = theme.get("declined_requests", [])
        if not (
            type(used_request) is int and 0 <= used_request <= len(pending)
            and declined_requests == list(range(1, used_request or len(pending) + 1))
        ):
            correction = "Виправ used_request і declined_requests за порядком пріоритету побажань."
            continue
        if (
            all(1 <= len(topic.split()) <= 8 for topic in (topic_uk, topic_ka))
            and mission_context
            and len(dialogue_steps) == 3
            and all(3 <= len(step.split()) <= 25 for step in dialogue_steps)
            and _valid_chat_dialogue(chat_dialogue)
        ):
            break
        correction = (
            "Потрібні назви теми до 8 слів, контекст місії, три кроки діалогу "
            "й три різні двомовні повідомлення до 10 слів із транслітерацією"
        )
    else:
        raise LessonContentError([correction])

    levels = [parse_level(learner["cefr_level"]) or 0 for learner in learners]

    def run(index, **retry):
        learner, partner = learners[index], learners[1 - index]
        is_uk = learner["target_lang"] == "uk"
        is_advanced = levels[index] > levels[1 - index]
        word_count = word_count_for_level(learner["cefr_level"])
        if is_advanced:
            word_count = max(word_count, word_count_for_level(partner["cefr_level"]) + 1)
        return _generate_one(
            learner=learner,
            topic_target=topic_uk if is_uk else topic_ka,
            topic_native=topic_ka if is_uk else topic_uk,
            mission_context=mission_context,
            dialogue_steps=dialogue_steps,
            chat_dialogue=chat_dialogue,
            partner_level=partner["cefr_level"],
            advanced_chat=is_advanced,
            known_words=known_map[learner["id"]],
            word_count=word_count,
            recent_topics=recent,
            **retry,
        )

    with ThreadPoolExecutor(max_workers=len(members)) as pool:
        results = list(pool.map(run, range(len(members))))

    if levels[0] != levels[1]:
        advanced_index = levels.index(max(levels))
        beginner_words = results[1 - advanced_index][0]["vocabulary"]
        if len(_shared_vocabulary(results[advanced_index][0]["vocabulary"], beginner_words)) > 1:
            words_to_avoid = ", ".join(word["native"] for word in beginner_words)
            results[advanced_index] = run(advanced_index, attempts=1, issues=[
                f"Для окремого складнішого словника заміни перетин із картками партнера. Його картки у перекладі: {words_to_avoid}"
            ])
            if len(_shared_vocabulary(results[advanced_index][0]["vocabulary"], beginner_words)) > 1:
                raise LessonContentError(["Словники учнів різного рівня мають відрізнятися за змістом"])

    with transaction.atomic():
        updated = Lesson.objects.filter(pk=lesson_id, status=Lesson.Status.GENERATING).update(
            topic=topic_uk,
            shared_json={
                "topic": {"uk": topic_uk, "ka": topic_ka},
                "mission_context": mission_context,
                "dialogue_steps": dialogue_steps,
                "chat_dialogue": chat_dialogue,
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
            lesson_requests.apply_decision(lesson, pending, used_request, declined_requests)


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


def _pair_progress(lesson, user):
    participants = list(lesson.participants.select_for_update(of=("self",)).select_related("user").order_by("pk"))
    me = next((part for part in participants if part.user_id == user.pk), None)
    if me is None:
        raise LessonError("Урок не знайдено", status=404)
    if len(participants) != 2 or any(part.user.room_id != lesson.room_id for part in participants):
        raise LessonError("Потрібні обидва учасники кімнати.", status=409, code="partner_required")
    return me, participants


@transaction.atomic
def mark_ready(user, lesson_id):
    lesson = _locked_lesson(user, lesson_id)
    me, _ = _pair_progress(lesson, user)
    if me.is_ready:
        return lesson
    if lesson.status not in (Lesson.Status.READY, Lesson.Status.ACTIVE):
        raise LessonError("Урок недоступний", status=409, code="lesson_not_ready")
    if not me.training_completed_at:
        drills = (me.lesson_json or {}).get("drills") or []
        progress, _ = _progress(me, drills)
        if not drills or progress["answered"] != len(drills):
            raise LessonError("Спочатку пройди всі вправи.", status=409, code="practice_not_finished")
        me.training_completed_at = timezone.now()
    me.is_ready = True
    me.ready_at = timezone.now()
    me.save(update_fields=["is_ready", "ready_at", "training_completed_at"])
    return lesson


def _locked_lesson(user, lesson_id):
    visible = get_lesson(user, lesson_id)
    return Lesson.objects.select_for_update().get(pk=visible.pk)


def _first_attempts(parts):
    first = DrillAttempt.objects.filter(
        participant_id=OuterRef("participant_id"), drill_id=OuterRef("drill_id"), practice_round=1,
    ).order_by("created_at", "pk").values("pk")[:1]
    return DrillAttempt.objects.filter(
        participant__in=parts, practice_round=1, pk=Subquery(first),
    ).order_by("-created_at", "-pk")


def _update_level(user, completed_at):
    since = CalibrationSession.objects.filter(
        user=user, status=CalibrationSession.Status.COMPLETED, completed_at__isnull=False,
    ).order_by("-completed_at").values_list("completed_at", flat=True).first()
    recent = LessonParticipant.objects.filter(
        user=user, lesson__status=Lesson.Status.COMPLETED, lesson__solo_user__isnull=True,
    ).order_by("-lesson__completed_at", "-lesson_id")
    if since:
        recent = recent.filter(lesson__completed_at__gte=since)
    recent = list(recent.values_list("pk", flat=True)[:20])
    attempts = list(_first_attempts(recent).values_list("participant_id", "is_correct")[:20])
    if not attempts:
        return user.cefr_level
    correct = sum(passed for _, passed in attempts)
    ordinal = parse_level(user.cefr_level)
    if ordinal is None:
        return user.cefr_level
    change = -1 if 2 * correct < len(attempts) else 0
    if len(recent) > 2 and len(attempts) == 20 and correct >= 18:
        latest = list(_first_attempts(recent[:2]).values_list("participant_id", "is_correct"))
        scores = [[passed for part, passed in latest if part == key] for key in recent[:2]]
        if all(score and 5 * sum(score) >= 4 * len(score) for score in scores):
            change = 1
    level = format_level(ordinal + change)
    if level != user.cefr_level:
        user.cefr_level = level
        user.level_updated_at = completed_at
        user.save(update_fields=["cefr_level", "level_updated_at"])
    return level


def _record_vocabulary_practice(participant, completed_at):
    first = dict(_first_attempts([participant.pk]).values_list("drill_id", "is_correct"))
    words = {}
    for drill in (participant.lesson_json or {}).get("drills") or []:
        if drill["id"] in first:
            for ref in drill.get("vocab_refs") or []:
                key = normalize_word(ref)
                words[key] = words.get(key, False) or first[drill["id"]]
    for passed in (False, True):
        matching = Vocabulary.objects.filter(
            user_id=participant.user_id, word_key__in=[key for key, correct in words.items() if correct == passed],
        )
        matching.update(
            times_practiced=F("times_practiced") + 1,
            times_correct=F("times_correct") + int(passed),
            last_practiced=completed_at,
        )
        if passed:
            matching.filter(status=Vocabulary.Status.LEARNING, interval_days__gte=21, times_correct__gte=3).update(
                status=Vocabulary.Status.LEARNED,
            )


@transaction.atomic
def confirm_mission(user, lesson_id):
    if not user.room_id:
        raise LessonError("Урок не знайдено", status=404)
    room = Room.objects.select_for_update().get(pk=user.room_id)
    lesson = _locked_lesson(user, lesson_id)
    me, participants = _pair_progress(lesson, user)
    if me.is_completed:
        return lesson
    if lesson.status not in (Lesson.Status.READY, Lesson.Status.ACTIVE) or not all(part.is_ready for part in participants):
        raise LessonError("Місія відкриється, коли обоє будуть готові.", status=409, code="mission_locked")
    now = timezone.now()
    me.is_completed = True
    me.completed_at = now
    me.save(update_fields=["is_completed", "completed_at"])
    if not all(part.is_completed for part in participants):
        return lesson

    lesson.status = Lesson.Status.COMPLETED
    lesson.completed_at = now
    lesson.save(update_fields=["status", "completed_at"])
    today = timezone.localdate(now)
    if room.last_streak_date != today:
        room.streak_days = room.streak_days + 1 if room.last_streak_date == today - timedelta(days=1) else 1
        room.last_streak_date = today
        room.save(update_fields=["streak_days", "last_streak_date"])

    users = get_user_model().objects.select_for_update().in_bulk(part.user_id for part in participants)
    levels = {}
    for part in participants:
        _record_vocabulary_practice(part, now)
        levels[str(part.user_id)] = _update_level(users[part.user_id], now)
    lesson.shared_json = {**(lesson.shared_json or {}), "level_after": levels}
    lesson.save(update_fields=["shared_json"])
    return lesson


def restart_practice(user, lesson_id, practice_round):
    lesson = get_lesson(user, lesson_id)
    with transaction.atomic():
        lesson = Lesson.objects.select_for_update().get(pk=lesson.pk, room_id=user.room_id)
        if lesson.status not in (Lesson.Status.READY, Lesson.Status.ACTIVE, Lesson.Status.COMPLETED):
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
    allowed_statuses = (Lesson.Status.READY, Lesson.Status.ACTIVE)
    if practice_round > 1:
        allowed_statuses += (Lesson.Status.COMPLETED,)
    if lesson.status not in allowed_statuses:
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
        if lesson.status not in allowed_statuses:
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


def _chat_for_client(lesson, user, content):
    target = user.target_lang
    native = user.native_lang
    show_transliteration = user.script_literacy != "fluent"
    personal_turns = content.get("chat_turns")
    if personal_turns:
        return {
            "turns": [
                {
                    "target": turn["target"],
                    "native": turn["native"],
                    "transliteration": turn["transliteration"] if show_transliteration else "",
                }
                for turn in personal_turns
            ],
            "extension": None,
        }
    turns = [
        {
            "target": turn[target],
            "native": turn[native],
            "transliteration": turn[f"{target}_transliteration"] if show_transliteration else "",
        }
        for turn in (lesson.shared_json or {}).get("chat_dialogue", [])
    ]
    own_extension = content.get("chat_extension") or []
    extension = None
    if own_extension:
        line = own_extension[0]
        extension = {
            "target": line["target"],
            "native": line["native"],
            "transliteration": line["transliteration"] if show_transliteration else "",
        }
    return {"turns": turns, "extension": extension}


def _topic(lesson, user, content):
    names = (lesson.shared_json or {}).get("topic") or {}
    return {
        "target": content.get("topic_target") or names.get(user.target_lang) or lesson.topic,
        "native": content.get("topic_native") or names.get(user.native_lang) or lesson.topic,
    }


def _level_after(lesson, participant):
    return ((lesson.shared_json or {}).get("level_after") or {}).get(str(participant.user_id), participant.level_before)


def lesson_history(user):
    return LessonParticipant.objects.filter(
        user=user, lesson__room_id=user.room_id, lesson__solo_user__isnull=True,
        lesson__status=Lesson.Status.COMPLETED,
    ).select_related("lesson").prefetch_related("lesson__participants__user").order_by("-lesson__completed_at", "-lesson_id")


def history_item(participant, user):
    lesson = participant.lesson
    return {
        "id": str(lesson.pk),
        "topic": _topic(lesson, user, participant.lesson_json or {}),
        "completed_at": lesson.completed_at.isoformat() if lesson.completed_at else None,
        "level_before": participant.level_before,
        "level_after": _level_after(lesson, participant),
        "theme_chooser": lesson_requests.chooser_payload(lesson.participants.all(), user, ()),
    }


def _mission_for_client(content, chat, unlocked):
    if not unlocked:
        return {"available": False}
    mission = content.get("live_mission") or {}
    sample = next(iter(chat["turns"]), {}) or next(iter((content.get("grammar") or {}).get("examples") or []), {})
    return {
        "available": True,
        "text_target": mission.get("text_target") or sample.get("target", ""),
        "text_native": mission.get("text_native") or sample.get("native", ""),
        "scenario": mission.get("scenario", ""),
        "hint": mission.get("hint", ""),
    }


def lesson_payload(lesson: Lesson, user, pending=None) -> dict:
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
    peer = partners[0] if partners else None
    if peer:
        other = peer.user
        partner = {
            "id": str(other.pk),
            "name": other.display_name or other.username,
            "is_ready": peer.is_ready,
            "is_completed": peer.is_completed,
            "training_completed": peer.training_completed_at is not None,
        }
    unlocked = bool(peer and participant.is_ready and peer.is_ready)
    sync_state = "training"
    if lesson.status == Lesson.Status.COMPLETED:
        sync_state = "completed"
    elif participant.is_completed:
        sync_state = "waiting_partner_confirm"
    elif unlocked:
        sync_state = "mission_unlocked"
    elif participant.is_ready:
        sync_state = "waiting_partner_ready"
    chat = _chat_for_client(lesson, user, content)
    if pending is None:
        pending = lesson_requests.pending_requests(lesson.room_id)

    return {
        "id": str(lesson.id),
        "status": lesson.status,
        "topic": _topic(lesson, user, content),
        "goal": content.get("goal") or "",
        "grammar": content.get("grammar") or {},
        "vocabulary": content.get("vocabulary") or [],
        "drills": _drills_for_client(drills),
        "live_mission": _mission_for_client(content, chat, unlocked),
        "chat_practice": chat,
        "sync_state": sync_state,
        "me_ready": participant.is_ready,
        "partner_ready": bool(peer and peer.is_ready),
        "mission_unlocked": unlocked,
        "me_confirmed": participant.is_completed,
        "theme_chooser": lesson_requests.chooser_payload([participant, *partners], user, pending),
        **lesson_requests.request_state(user, pending),
        "completed_at": lesson.completed_at.isoformat() if lesson.completed_at else None,
        "estimated_minutes": content.get("estimated_minutes", 8),
        "level_before": participant.level_before,
        "level_after": _level_after(lesson, participant) if lesson.status == Lesson.Status.COMPLETED else None,
        "practice_round": participant.practice_round,
        "progress": progress,
        "attempts": attempts,
        "training_completed": bool(drills) and progress["answered"] == progress["total"],
        "is_solo": False,
        "partner": partner,
        "poll_after_ms": 7000 if lesson.status in (Lesson.Status.READY, Lesson.Status.ACTIVE) else 0,
    }
