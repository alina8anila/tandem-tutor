"""Побажання пари та локальні підказки для вибору теми."""

from django.db import transaction

from tutor.models import CalibrationSession, Lesson, LessonParticipant, LessonRequest, Room, normalize_word
from tutor.services.languages import teaching_language, uses_teaching_script
from tutor.services.level import parse_level

TOPICS = {
    "A0": (
        ("Знайомство й вітання", "გაცნობა და მისალმება", "Introducing yourself"),
        ("Запитати час заняття", "გაკვეთილის დროის კითხვა", "Asking when class starts"),
        ("Замовити напій", "სასმლის შეკვეთა", "Ordering a drink"),
        ("Запитати дорогу до метро", "მეტრომდე გზის კითხვა", "Asking the way to the metro"),
        ("Домовитися про зустріч", "შეხვედრაზე შეთანხმება", "Arranging to meet"),
        ("Назвати улюблену їжу", "საყვარელი კერძის დასახელება", "Talking about favorite food"),
    ),
    "A1": (
        ("Домовитися про спільне навчання", "ერთად სწავლაზე შეთანხმება", "Arranging a study session"),
        ("Запитати про домашнє завдання", "საშინაო დავალებაზე კითხვა", "Asking about homework"),
        ("Спланувати вихідні", "შაბათ-კვირის დაგეგმვა", "Making weekend plans"),
        ("Купити квиток на поїзд", "მატარებლის ბილეთის ყიდვა", "Buying a train ticket"),
        ("Попросити повторити пояснення", "ახსნის გამეორების თხოვნა", "Asking someone to repeat an explanation"),
        ("Перенести зустріч на інший час", "შეხვედრის სხვა დროზე გადატანა", "Rescheduling a meeting"),
    ),
    "A2": (
        ("Обговорити, як готуватися до іспиту", "გამოცდისთვის მომზადების განხილვა", "Discussing how to prepare for an exam"),
        ("Запропонувати зміни до спільного проєкту", "ერთობლივ პროექტში ცვლილებების შეთავაზება", "Suggesting changes to a shared project"),
        ("Порівняти варіанти поїздки", "მოგზაურობის ვარიანტების შედარება", "Comparing travel options"),
        ("Пояснити проблему з бронюванням", "ჯავშნის პრობლემის ახსნა", "Explaining a booking problem"),
        ("Порадити книжку чи фільм", "წიგნის ან ფილმის რეკომენდაცია", "Recommending a book or movie"),
        ("Домовитися про розподіл завдань", "დავალებების განაწილებაზე შეთანხმება", "Dividing up tasks"),
    ),
}


def pending_requests(room_id):
    if not room_id:
        return []
    return list(LessonRequest.objects.filter(
        room_id=room_id, user__room_id=room_id, status=LessonRequest.Status.PENDING,
    ).select_related("user").order_by("created_at", "pk"))


def ready_first(participants, pending):
    ready = [part for part in participants if part.is_ready and part.ready_at]
    if not ready:
        return None
    order = {item.user_id: index for index, item in enumerate(pending)}
    return min(ready, key=lambda part: (part.ready_at, order.get(part.user_id, len(order)), part.user_id))


def chooser_payload(participants, user, pending):
    chooser = ready_first(participants, pending)
    if not chooser:
        return None
    return {
        "id": str(chooser.user_id),
        "name": chooser.user.display_name or chooser.user.username,
        "is_me": chooser.user_id == user.pk,
    }


def ordered_for_generation(room_id, pending):
    previous = Lesson.objects.filter(
        room_id=room_id, solo_user__isnull=True, status=Lesson.Status.COMPLETED,
    ).order_by("-completed_at", "-pk").first()
    if not previous or len(pending) < 2:
        return pending
    chooser = ready_first(previous.participants.all(), pending)
    return sorted(pending, key=lambda item: item.user_id != chooser.user_id) if chooser else pending


def _serialize(item):
    if item is None:
        return None
    return {
        "id": item.pk,
        "prompt": item.prompt,
        "status": item.status,
        "name": item.user.display_name or item.user.username,
    }


def request_state(user, pending=None):
    pending = pending_requests(user.room_id) if pending is None else pending
    return {
        "next_lesson_request": _serialize(next((item for item in pending if item.user_id == user.pk), None)),
        "partner_request": _serialize(next((item for item in pending if item.user_id != user.pk), None)),
    }


def current_chooser(user, pending):
    if not user.room_id:
        return None, None
    pair = LessonParticipant.objects.filter(
        lesson__room_id=user.room_id, lesson__solo_user__isnull=True, user__room_id=user.room_id,
        lesson__status__in=[Lesson.Status.READY, Lesson.Status.ACTIVE, Lesson.Status.COMPLETED],
    )
    latest = pair.order_by("-lesson__created_at", "-lesson_id").values_list("lesson_id", flat=True).first()
    participants = list(pair.filter(lesson_id=latest).select_related("user")) if latest else []
    return latest, chooser_payload(participants, user, pending)


def panel(user):
    pending = pending_requests(user.room_id)
    result = request_state(user, pending)
    latest, result["theme_chooser"] = current_chooser(user, pending)
    result["suggestions"] = suggestions(user)
    discarded = LessonRequest.objects.filter(
        room_id=user.room_id, user=user, status=LessonRequest.Status.DISCARDED, lesson_id=latest,
    ).select_related("user").first() if latest else None
    result["last_declined"] = _serialize(discarded)
    return result


def suggestions(user):
    language = teaching_language(user.native_lang)
    column = {"uk": 0, "ka": 1, "en": 2}[language]
    ordinal = parse_level(user.cefr_level) or 0
    band = "A0" if ordinal < 10 else "A1" if ordinal < 20 else "A2"
    history = list(Lesson.objects.filter(
        room_id=user.room_id, solo_user__isnull=True,
        status__in=[Lesson.Status.READY, Lesson.Status.ACTIVE, Lesson.Status.COMPLETED],
    ).order_by("-created_at").values_list("pk", "topic", "shared_json")[:10])
    seen = {
        normalize_word((content.get("topic") or {}).get(language) or topic)
        for _, topic, content in history
    }
    used_topics = LessonRequest.objects.filter(
        lesson_id__in=[key for key, _, _ in history], status=LessonRequest.Status.USED,
    ).values_list("prompt", flat=True)
    seen.update(map(normalize_word, used_topics))
    completed = CalibrationSession.objects.filter(
        user=user, status=CalibrationSession.Status.COMPLETED, prompt_version="cal-v3",
    ).order_by("-completed_at").values_list("answers", flat=True).first() or []
    interests = next((item["answers"] for item in completed if item.get("step") == 1), [])
    result = []
    for text, reason in [
        *((interest, "interest") for interest in interests[:2]),
        (user.recommended_topic, "recommended"),
        *((topic[column], "level") for topic in TOPICS[band]),
        *((topic[column], "level") for topic in TOPICS["A0"]),
    ]:
        key = normalize_word(text)
        if not key or key in seen or len(text) > 120 or not uses_teaching_script(text, language):
            continue
        seen.add(key)
        result.append({"text": text, "reason": reason})
        if len(result) == 4:
            break
    return result


@transaction.atomic
def save(user, prompt):
    Room.objects.select_for_update().get(pk=user.room_id)
    existing = LessonRequest.objects.filter(room_id=user.room_id, user=user, status=LessonRequest.Status.PENDING)
    current = existing.first()
    if current and current.prompt == prompt:
        return
    existing.update(status=LessonRequest.Status.DISCARDED)
    LessonRequest.objects.create(room_id=user.room_id, user=user, prompt=prompt)


@transaction.atomic
def discard(user, request_id):
    Room.objects.select_for_update().get(pk=user.room_id)
    return LessonRequest.objects.filter(
        pk=request_id, room_id=user.room_id, user=user, status=LessonRequest.Status.PENDING,
    ).update(status=LessonRequest.Status.DISCARDED)


def apply_decision(lesson, pending, used_rank, declined_ranks):
    for rank, status in [(rank, LessonRequest.Status.DISCARDED) for rank in declined_ranks] + (
        [(used_rank, LessonRequest.Status.USED)] if used_rank else []
    ):
        LessonRequest.objects.filter(
            pk=pending[rank - 1].pk, status=LessonRequest.Status.PENDING,
        ).update(lesson=lesson, status=status)
