"""Черга флешкарток і розклад повторення."""

from datetime import UTC, timedelta
from math import ceil

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from fsrs import Card, Rating, Scheduler, State

from tutor.models import Vocabulary, VocabularyReview

DAILY_LIMIT = 20
LEARN_AHEAD_LIMIT = timedelta(minutes=20)
RATINGS = {
    VocabularyReview.Result.AGAIN: Rating.Again,
    VocabularyReview.Result.HARD: Rating.Hard,
    VocabularyReview.Result.GOOD: Rating.Good,
    VocabularyReview.Result.EASY: Rating.Easy,
}
SCHEDULER = Scheduler(desired_retention=0.9, enable_fuzzing=False)


class ReviewError(Exception):
    def __init__(self, code):
        self.code = code


def due_words(user, now=None):
    now = now or timezone.now()
    return Vocabulary.objects.filter(user=user).exclude(status=Vocabulary.Status.KNOWN).filter(
        Q(next_review_at__isnull=True) | Q(next_review_at__lte=now)
    ).order_by(F("next_review_at").asc(nulls_first=True), "created_at", "pk")


def _reviewed(user, today):
    return VocabularyReview.objects.filter(word__user=user, reviewed_on=today).order_by().values("word_id").distinct()


def _schedule(word, now):
    if word.review_state:
        return Card.from_dict(word.review_state)
    if word.interval_days and word.next_review_at:
        # Old schedules have a due date and interval, which approximate the last rating date.
        due = word.next_review_at.astimezone(UTC)
        return Card(
            card_id=word.pk, state=State.Review, due=due,
            last_review=due - timedelta(days=word.interval_days),
            stability=float(word.interval_days), difficulty=5.0,
        )
    return Card(card_id=word.pk, due=now)


def rating_delays(word, now):
    card = _schedule(word, now)
    return {
        result: ceil((SCHEDULER.review_card(card, rating, review_datetime=now)[0].due - now).total_seconds())
        for result, rating in RATINGS.items()
    }


def _upcoming_learning(user, now):
    return Vocabulary.objects.filter(
        user=user, interval_days=0, next_review_at__gt=now,
        review_state__state__in=(State.Learning, State.Relearning),
    ).exclude(status=Vocabulary.Status.KNOWN)


def deck(user):
    now = timezone.now().astimezone(UTC)
    reviewed = _reviewed(user, timezone.localdate(now))
    remaining = max(0, DAILY_LIMIT - reviewed.count())
    available = due_words(user, now)
    cards = list(available.filter(pk__in=reviewed)[:DAILY_LIMIT])
    if remaining:
        cards += list(available.exclude(pk__in=reviewed)[:remaining])
    if cards:
        return cards, remaining, None, now

    upcoming = _upcoming_learning(user, now).filter(next_review_at__lte=now + timedelta(minutes=30))
    if not remaining:
        upcoming = upcoming.filter(pk__in=reviewed)
    next_word = upcoming.order_by("next_review_at", "pk").first()
    if next_word is None:
        return cards, remaining, None, now
    next_learning_at = next_word.next_review_at - LEARN_AHEAD_LIMIT
    if next_learning_at <= now:
        return [next_word], remaining, None, now
    return cards, remaining, next_learning_at, now


@transaction.atomic
def review(user, word_id, result, review_id):
    get_user_model().objects.select_for_update().only("pk").get(pk=user.pk)
    word = Vocabulary.objects.select_for_update().filter(pk=word_id, user=user).first()
    if word is None:
        raise ReviewError("vocabulary_missing")
    previous = VocabularyReview.objects.filter(pk=review_id).values("word_id", "result").first()
    if previous:
        if previous == {"word_id": word.pk, "result": result}:
            return word
        raise ReviewError("review_conflict")
    if word.status == Vocabulary.Status.KNOWN:
        raise ReviewError("vocabulary_not_learning")

    now = timezone.now().astimezone(UTC)
    if word.next_review_at and word.next_review_at > now:
        can_learn_ahead = _upcoming_learning(user, now).filter(
            pk=word.pk, next_review_at__lte=now + LEARN_AHEAD_LIMIT,
        ).exists()
        if not can_learn_ahead:
            raise ReviewError("vocabulary_not_due")
    today = timezone.localdate(now)
    reviewed = _reviewed(user, today)
    if not reviewed.filter(word=word).exists() and reviewed.count() >= DAILY_LIMIT:
        raise ReviewError("vocabulary_daily_limit")

    card, _ = SCHEDULER.review_card(_schedule(word, now), RATINGS[result], review_datetime=now)
    word.review_state = card.to_dict()
    word.next_review_at = card.due
    word.interval_days = (card.due - now).days
    word.times_practiced += 1
    word.last_practiced = now
    if result != VocabularyReview.Result.AGAIN:
        word.times_correct += 1
    if card.state != State.Review:
        word.status = Vocabulary.Status.LEARNING
    elif word.interval_days >= 21 and word.times_correct >= 3:
        word.status = Vocabulary.Status.LEARNED
    word.save(update_fields=[
        "times_practiced", "times_correct", "last_practiced", "interval_days", "next_review_at", "status", "review_state",
    ])
    VocabularyReview.objects.create(id=review_id, word=word, reviewed_on=today, result=result)
    return word
