import json
from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from tutor.models import (
    CalibrationSession,
    DrillAttempt,
    Lesson,
    LessonParticipant,
    LessonRequest,
    Room,
    Vocabulary,
)
from tutor.services import checks as check_service
from tutor.services import lessons as lesson_service
from tutor.services.ai import mock as ai_mock
from tutor.services.lessons import word_count_for_level
from tutor.services.ai.client import AIError

PASSWORD = "Str0ngPass!123"
GENERATE_URL = "/api/v1/lessons/generate/"
CURRENT_URL = "/api/v1/lessons/current/"
TOPIC_URL = "/api/v1/lesson-requests/"


def detail_url(lesson_id):
    return f"/api/v1/lessons/{lesson_id}/"


def answer_url(lesson_id, drill_id):
    return f"/api/v1/lessons/{lesson_id}/drills/{drill_id}/answer/"


def make_user(
    username="alina",
    target_lang="ka",
    *,
    calibrated=True,
    room=None,
    level="A0.2",
):
    native = "uk" if target_lang == "ka" else "ka"
    room = room or Room.objects.create(lang_a=target_lang, lang_b=native)
    return User.objects.create_user(
        username=username,
        password=PASSWORD,
        display_name=username.title(),
        room=room,
        target_lang=target_lang,
        native_lang=native,
        explanation_lang=native,
        cefr_level=level,
        is_calibrated=calibrated,
        survey_completed_at=timezone.now(),
    )


def make_paired_user(username="alina", target_lang="ka"):
    user = make_user(username, target_lang)
    make_user(f"{username}_partner", user.native_lang, room=user.room)
    return user


def make_pair():
    room = Room.objects.create(lang_a="ka", lang_b="uk")
    alina = make_user("alina", "ka", room=room, level="A0.2")
    giorgi = make_user("giorgi", "uk", room=room, level="A1.1")
    return room, alina, giorgi


class LessonAPITestCase(APITestCase):
    def generate(self, *, solo=False):
        def run(lesson_id, member_ids):
            try:
                lesson_service._build(lesson_id, member_ids)
            except lesson_service.LessonContentError:
                lesson_service._fail_generation(lesson_id, "content_invalid")
            except AIError:
                lesson_service._fail_generation(lesson_id, "ai_failed")

        with patch.object(lesson_service, "_enqueue_generation", side_effect=run):
            with self.captureOnCommitCallbacks(execute=True):
                return self.client.post(GENERATE_URL, {"solo": solo}, format="json")


class PairMissionTests(LessonAPITestCase):
    def practice(self, lesson, user):
        self.client.force_authenticate(user)
        participant = lesson.participants.get(user=user)
        for drill in participant.lesson_json["drills"]:
            result = self.client.post(answer_url(lesson.pk, drill["id"]), {
                "answer": drill["accepted_answers"][0],
            }, format="json")
            assert result.status_code == 200 and result.data["is_correct"], result.data
        return participant

    def test_pair_completes_mission_once_and_can_start_the_next_lesson(self):
        room, first, second = make_pair()
        self.client.force_authenticate(first)
        lesson = Lesson.objects.get(pk=self.generate().data["id"])
        ready = f"/api/v1/lessons/{lesson.pk}/ready/"
        confirm = f"/api/v1/lessons/{lesson.pk}/mission/confirm/"
        assert self.client.post(ready).data["code"] == "practice_not_finished"
        assert self.client.post(confirm).data["code"] == "mission_locked"
        assert self.client.get(detail_url(lesson.pk)).data["lesson"]["live_mission"] == {"available": False}

        first_part = self.practice(lesson, first)
        first_ready = self.client.post(ready)
        assert first_ready.status_code == 200
        assert first_ready.data["theme_chooser"]["is_me"] is True
        assert first_ready.data["lesson"]["sync_state"] == "waiting_partner_ready"
        first_part.refresh_from_db()
        ready_at = first_part.ready_at
        assert self.client.post(ready).status_code == 200
        first_part.refresh_from_db()
        assert first_part.ready_at == ready_at
        assert self.client.post(confirm).data["code"] == "mission_locked"

        self.practice(lesson, second)
        second_ready = self.client.post(ready).data
        assert second_ready["theme_chooser"]["id"] == str(first.pk)
        assert second_ready["theme_chooser"]["is_me"] is False
        assert second_ready["mission_unlocked"] is True
        assert second_ready["lesson"]["live_mission"]["text_target"]
        assert self.client.post(confirm).data["lesson"]["sync_state"] == "waiting_partner_confirm"
        Lesson.objects.filter(pk=lesson.pk).update(created_at=timezone.now() - timedelta(days=10))
        assert self.client.get(CURRENT_URL).data["lesson"]["id"] == str(lesson.pk)
        room.refresh_from_db()
        assert room.streak_days == 0

        self.client.force_authenticate(first)
        result = self.client.post(confirm).data["lesson"]
        assert result["sync_state"] == "completed"
        assert result["completed_at"]
        assert self.client.post(confirm).data["lesson"]["completed_at"] == result["completed_at"]
        room.refresh_from_db()
        assert room.streak_days == 1
        assert room.last_streak_date == timezone.localdate()
        assert set(Vocabulary.objects.filter(user=first, times_practiced__gt=0).values_list("times_practiced", flat=True)) == {1}
        assert self.client.get(CURRENT_URL).data["lesson"] is None
        history = self.client.get("/api/v1/lessons/history/").data
        assert [item["id"] for item in history["results"]] == [str(lesson.pk)]
        assert history["results"][0]["theme_chooser"]["is_me"] is True
        assert "drills" not in history["results"][0]
        replay = self.client.post(f"/api/v1/lessons/{lesson.pk}/replay/", {"practice_round": 1})
        assert replay.data["lesson"]["status"] == "completed"
        assert replay.data["lesson"]["practice_round"] == 2
        drill = first_part.lesson_json["drills"][0]
        answer = self.client.post(answer_url(lesson.pk, drill["id"]), {
            "practice_round": 2, "answer": drill["accepted_answers"][0],
        })
        assert answer.status_code == 200
        assert self.client.get(CURRENT_URL).data["lesson"] is None
        assert self.generate().data["id"] != str(lesson.pk)

        self.client.force_authenticate(make_user("outsider"))
        assert self.client.post(ready).status_code == 404
        assert self.client.post(confirm).status_code == 404
        assert self.client.get("/api/v1/lessons/history/").data["count"] == 0

    def test_finished_lesson_updates_streak_once_per_calendar_day(self):
        room, first, second = make_pair()
        today = timezone.localdate()
        room.streak_days = 2
        room.last_streak_date = today - timedelta(days=1)
        room.save(update_fields=["streak_days", "last_streak_date"])
        for _ in range(2):
            lesson = Lesson.objects.create(room=room, status=Lesson.Status.ACTIVE)
            for user in (first, second):
                LessonParticipant.objects.create(lesson=lesson, user=user, is_ready=True, ready_at=timezone.now())
            self.client.force_authenticate(first)
            url = f"/api/v1/lessons/{lesson.pk}/mission/confirm/"
            assert self.client.post(url).status_code == 200
            self.client.force_authenticate(second)
            assert self.client.post(url).data["lesson"]["status"] == "completed"
        room.refresh_from_db()
        assert room.streak_days == 3
        assert room.last_streak_date == today

    def test_adaptation_uses_first_round_and_ignores_retries(self):
        user = make_user()
        now = timezone.now()
        CalibrationSession.objects.create(
            user=user, status=CalibrationSession.Status.COMPLETED, completed_at=now - timedelta(days=7),
        )
        for index in range(7):
            lesson = Lesson.objects.create(
                room=user.room, status=Lesson.Status.COMPLETED, completed_at=now - timedelta(hours=7 - index),
            )
            part = LessonParticipant.objects.create(user=user, lesson=lesson)
            for drill in ("d1", "d2", "d3"):
                DrillAttempt.objects.create(participant=part, drill_id=drill, is_correct=True, practice_round=1)
                DrillAttempt.objects.create(participant=part, drill_id=drill, is_correct=False, practice_round=2)
            if index < 6:
                assert lesson_service._update_level(user, now) == "A0.2"
        assert lesson_service._update_level(user, now) == "A0.3"
        assert user.level_updated_at == now
        CalibrationSession.objects.create(user=user, status=CalibrationSession.Status.COMPLETED, completed_at=now)
        recent = Lesson.objects.create(room=user.room, status=Lesson.Status.COMPLETED, completed_at=now)
        part = LessonParticipant.objects.create(user=user, lesson=recent)
        for passed in (False, False, True):
            DrillAttempt.objects.create(participant=part, drill_id="d1", is_correct=passed)
        assert lesson_service._update_level(user, now) == "A0.2"


class LessonGenerationTests(LessonAPITestCase):
    @override_settings(CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "lesson-topic-limit"},
    })
    def test_topics_can_be_changed_more_than_three_times_in_a_day(self):
        _, first, _ = make_pair()
        self.client.force_authenticate(first)
        assert self.client.post(TOPIC_URL, {"prompt": ""}).status_code == 400
        for prompt in ("Навчання", "Робота", "Подорожі", "Кафе"):
            assert self.client.post(TOPIC_URL, {"prompt": prompt}).status_code == 201
        assert self.client.get(TOPIC_URL).data["next_lesson_request"]["prompt"] == "Кафе"
        assert LessonRequest.objects.filter(user=first, status=LessonRequest.Status.PENDING).count() == 1

    def test_winner_topic_uses_existing_theme_call_even_when_partner_starts_generation(self):
        room, winner, partner = make_pair()
        previous = Lesson.objects.create(room=room, status=Lesson.Status.COMPLETED, completed_at=timezone.now())
        for user, offset in ((winner, 2), (partner, 1)):
            LessonParticipant.objects.create(
                lesson=previous, user=user, is_ready=True, ready_at=timezone.now() - timedelta(seconds=offset),
            )
        self.client.force_authenticate(partner)
        assert self.client.post(TOPIC_URL, {"prompt": "კაფე"}, format="json").status_code == 201
        self.client.force_authenticate(winner)
        assert self.client.post(TOPIC_URL, {"prompt": "Про навчання"}, format="json").status_code == 201
        self.client.force_authenticate(partner)

        theme = ai_mock.generate_theme()
        theme.update(topic_uk="Домовляємося про час заняття", topic_ka="გაკვეთილის დროზე შეთანხმება", used_request=1)
        with patch("tutor.services.ai.lessons.generate_theme", return_value=(theme, "mock")) as generate:
            response = self.generate()
        assert generate.call_args.kwargs["topic_requests"] == [
            {"rank": 1, "topic": "Про навчання"}, {"rank": 2, "topic": "კაფე"},
        ]
        lesson = Lesson.objects.get(pk=response.data["id"], status=Lesson.Status.READY)
        assert lesson.topic == "Домовляємося про час заняття"
        assert self.client.get(detail_url(lesson.pk)).data["lesson"]["topic"]["target"] == lesson.topic
        assert LessonRequest.objects.get(user=winner).status == LessonRequest.Status.USED
        assert LessonRequest.objects.get(user=partner).status == LessonRequest.Status.PENDING

    def test_declined_topic_falls_back_to_partner_and_is_recorded_only_after_success(self):
        room, first, second = make_pair()
        LessonRequest.objects.create(room=room, user=first, prompt="?", status=LessonRequest.Status.PENDING)
        LessonRequest.objects.create(room=room, user=second, prompt="კაფე", status=LessonRequest.Status.PENDING)
        self.client.force_authenticate(first)
        with patch("tutor.services.ai.lessons.generate_user_lesson", side_effect=AIError("down")):
            self.generate()
        assert LessonRequest.objects.filter(status=LessonRequest.Status.PENDING).count() == 2
        self.generate()
        assert self.client.get(TOPIC_URL).data["last_declined"]["prompt"] == "?"
        assert LessonRequest.objects.get(user=second).status == LessonRequest.Status.USED

    def test_topics_are_personalized_and_only_owner_can_remove_a_wish(self):
        room, first, second = make_pair()
        CalibrationSession.objects.create(
            user=first, status=CalibrationSession.Status.COMPLETED, prompt_version="cal-v3",
            answers=[{"step": 1, "answers": ["Навчання", "Подорожі"]}],
        )
        Lesson.objects.create(room=room, topic="Навчання", status=Lesson.Status.COMPLETED)
        self.client.force_authenticate(first)
        topics = self.client.get(TOPIC_URL).data["suggestions"]
        assert topics[0] == {"text": "Подорожі", "reason": "interest"}
        assert any(item["reason"] == "level" for item in topics)
        assert "Навчання" not in [item["text"] for item in topics]
        self.client.post(TOPIC_URL, {"prompt": "Навчання"}, format="json")
        saved = self.client.post(TOPIC_URL, {"prompt": "Час заняття"}, format="json")
        topic_id = saved.data["next_lesson_request"]["id"]
        assert LessonRequest.objects.filter(user=first, status=LessonRequest.Status.PENDING).count() == 1
        self.client.force_authenticate(second)
        assert self.client.get(TOPIC_URL).data["partner_request"]["prompt"] == "Час заняття"
        assert self.client.delete(f"{TOPIC_URL}{topic_id}/").status_code == 404
        self.client.force_authenticate(first)
        assert self.client.delete(f"{TOPIC_URL}{topic_id}/").status_code == 204
        assert self.client.get(TOPIC_URL).data["next_lesson_request"] is None

    def test_requires_auth(self):
        assert self.generate().status_code == 401

    def test_requires_calibration(self):
        user = make_user(calibrated=False)
        self.client.force_authenticate(user)

        response = self.generate()

        assert response.status_code == 400
        assert "калібрування" in response.data["detail"].lower()

    def test_calibration_focus_is_only_sent_for_the_first_lesson(self):
        user = make_user()
        user.starting_focus = "Абетка й перші вітання"
        user.recommended_topic = "Знайомство"
        user.save(update_fields=["starting_focus", "recommended_topic"])

        first = lesson_service._learner(user)
        assert first["starting_focus"] == "Абетка й перші вітання"
        assert first["recommended_topic"] == "Знайомство"

        lesson = Lesson.objects.create(room=user.room, topic="Знайомство")
        LessonParticipant.objects.create(lesson=lesson, user=user)

        second = lesson_service._learner(user)
        assert second["starting_focus"] == ""
        assert second["recommended_topic"] == ""

    def test_partner_not_calibrated_blocks_pair(self):
        room, alina, giorgi = make_pair()
        giorgi.is_calibrated = False
        giorgi.save(update_fields=["is_calibrated"])
        self.client.force_authenticate(alina)

        response = self.generate()

        assert response.status_code == 409
        assert response.data["code"] == "partner_not_calibrated"
        assert Lesson.objects.filter(room=room).count() == 0

    def test_single_learner_cannot_start_lesson(self):
        user = make_user()
        self.client.force_authenticate(user)

        response = self.generate()

        assert response.status_code == 409
        assert response.data["code"] == "partner_required"
        assert not Lesson.objects.exists()

    def test_paired_generation_creates_ready_lesson(self):
        user = make_paired_user()
        self.client.force_authenticate(user)

        response = self.generate()

        assert response.status_code == 201, response.data
        lesson = Lesson.objects.get(room=user.room)
        assert lesson.status == Lesson.Status.READY
        assert lesson.ready_at is not None
        assert response.data["is_solo"] is False
        assert response.data["status"] == "generating"
        assert "drills" not in response.data
        response = self.client.get(CURRENT_URL).data["lesson"]
        assert response["partner"] is not None
        assert len(response["drills"]) == 3
        assert response["estimated_minutes"] == 8
        assert 7 <= response["estimated_minutes"] <= 10

        participant = LessonParticipant.objects.get(lesson=lesson, user=user)
        assert participant.level_before == "A0.2"
        assert participant.lesson_json["topic_target"]
        assert len(participant.lesson_json["drills"]) == 3

        words = Vocabulary.objects.filter(user=user)
        assert words.count() == word_count_for_level(user.cefr_level)
        assert set(words.values_list("status", flat=True)) == {"learning"}
        assert set(words.values_list("source", flat=True)) == {"lesson"}

    def test_generate_is_idempotent_and_does_not_call_ai_again(self):
        user = make_paired_user()
        self.client.force_authenticate(user)

        with patch(
            "tutor.services.ai.mock.generate_user_lesson",
            wraps=ai_mock.generate_user_lesson,
        ) as generate:
            first = self.generate()
            second = self.generate()

        assert first.status_code == 201
        assert second.status_code == 200
        assert first.data["id"] == second.data["id"]
        assert Lesson.objects.filter(room=user.room).count() == 1
        assert generate.call_count == 2

    def test_pair_generates_two_personal_lessons(self):
        room, alina, giorgi = make_pair()
        giorgi.cefr_level = "A2.0"
        giorgi.save(update_fields=["cefr_level"])
        self.client.force_authenticate(alina)

        response = self.generate()

        assert response.status_code == 201, response.data
        lesson = Lesson.objects.get(room=room)
        assert lesson.participants.count() == 2
        parts = {part.user_id: part for part in lesson.participants.all()}
        assert parts[alina.pk].lesson_json["topic_target"]
        assert parts[giorgi.pk].lesson_json["topic_target"]
        assert (
            parts[alina.pk].lesson_json["topic_target"]
            != parts[giorgi.pk].lesson_json["topic_target"]
        )
        assert self.client.get(CURRENT_URL).data["lesson"]["partner"]["id"] == str(giorgi.pk)
        assert response.data["is_solo"] is False
        assert Vocabulary.objects.filter(user=alina).count() == 4
        assert parts[alina.pk].level_before == "A0.2"
        assert parts[giorgi.pk].level_before == "A2.0"
        assert Vocabulary.objects.filter(user=giorgi).count() == 5

    def test_mixed_levels_get_different_chat_turns_on_the_same_topic(self):
        room, beginner, advanced = make_pair()
        advanced.cefr_level = "A2.0"
        advanced.save(update_fields=["cefr_level"])
        self.client.force_authenticate(beginner)
        response = self.generate()
        assert response.status_code == 201

        beginner_lesson = self.client.get(CURRENT_URL).data["lesson"]
        beginner_chat = beginner_lesson["chat_practice"]
        self.client.force_authenticate(advanced)
        advanced_lesson = self.client.get(CURRENT_URL).data["lesson"]
        advanced_chat = advanced_lesson["chat_practice"]

        assert beginner_lesson["topic"]["native"] == advanced_lesson["topic"]["target"]
        assert len(beginner_chat["turns"]) == len(advanced_chat["turns"]) == 3
        assert {line["native"] for line in beginner_chat["turns"]}.isdisjoint(
            line["target"] for line in advanced_chat["turns"]
        )

        assert beginner_chat["extension"] is advanced_chat["extension"] is None
        assert len(beginner_lesson["vocabulary"]) == 4
        assert len(advanced_lesson["vocabulary"]) == 5
        assert {word["target"] for word in beginner_lesson["vocabulary"]}.isdisjoint(
            word["native"] for word in advanced_lesson["vocabulary"]
        )
        lesson = Lesson.objects.get(room=room)
        assert not lesson.participants.get(user=beginner).lesson_json["chat_turns"]
        personal = lesson.participants.get(user=advanced).lesson_json["chat_turns"]
        assert [turn["vocab_ref"] for turn in personal] == ["з собою", "без цукру", "з вівсяним молоком"]
        for line, turn in zip(advanced_chat["turns"], personal, strict=True):
            assert turn["vocab_ref"] in line["target"]
            assert "vocab_ref" not in line
        assert advanced_lesson["live_mission"] == {"available": False}

    def test_overlapping_cards_retry_only_the_higher_level_lesson(self):
        _, beginner, advanced = make_pair()
        self.client.force_authenticate(beginner)

        def generate_content(*, learner, correction, word_count, advanced_chat, **kwargs):
            content = ai_mock.generate_user_lesson(
                target_lang=learner["target_lang"], cefr_level=learner["cefr_level"],
                word_count=word_count, advanced_chat=advanced_chat,
            )
            if advanced_chat and not correction:
                basic_cards = ai_mock.generate_user_lesson(target_lang=learner["target_lang"])["vocabulary"]
                content["vocabulary"][-2:] = basic_cards[:2]
            return content, "mock"

        with patch("tutor.services.ai.lessons.generate_user_lesson", side_effect=generate_content) as generate:
            response = self.generate()

        assert Lesson.objects.get(pk=response.data["id"]).status == Lesson.Status.READY
        beginner_calls = [call for call in generate.call_args_list if call.kwargs["learner"]["id"] == str(beginner.pk)]
        advanced_calls = [call for call in generate.call_args_list if call.kwargs["learner"]["id"] == str(advanced.pk)]
        assert len(beginner_calls) == 1
        assert len(advanced_calls) == 2
        assert "я хочу" in advanced_calls[1].kwargs["correction"]

    def test_a2_lesson_accepts_a_longer_two_sentence_example(self):
        _, beginner, advanced = make_pair()
        advanced.cefr_level = "A2.0"
        advanced.save(update_fields=["cefr_level"])
        self.client.force_authenticate(beginner)
        generate_lesson = lesson_service.ai_lessons.generate_user_lesson
        example = "Мені теж каву з собою, будь ласка. А ти хочеш додати молоко чи корицю до свого напою?"
        translation = "მეც ყავა წასაღებად, გთხოვ. შენს სასმელში რძე გინდა თუ დარიჩინი?"
        transliteration = "Meni tezh kavu z soboiu, bud laska. A ty khochesh dodaty moloko chy korytsiu do svoho napoiu?"

        def generate_content(**kwargs):
            content, model = generate_lesson(**kwargs)
            if kwargs["learner"]["id"] == str(advanced.pk):
                content["vocabulary"][0].update(
                    example_target=example, example_native=translation, example_transliteration=transliteration,
                )
                content["chat_turns"][0].update(target=example, native=translation, transliteration=transliteration)
            return content, model

        with patch("tutor.services.ai.lessons.generate_user_lesson", side_effect=generate_content) as generate:
            response = self.generate()

        self.client.force_authenticate(advanced)
        lesson = self.client.get(detail_url(response.data["id"])).data["lesson"]
        assert lesson["chat_practice"]["turns"][0]["target"] == example
        assert lesson["vocabulary"][0]["example_target"] == example
        assert generate.call_count == 2

    def test_client_payload_never_leaks_accepted_answers(self):
        user = make_paired_user()
        self.client.force_authenticate(user)

        generated = self.generate()
        current = self.client.get(CURRENT_URL)
        detail = self.client.get(detail_url(generated.data["id"]))

        for response in (generated, current, detail):
            assert response.status_code in (200, 201)
            body = json.dumps(response.data, ensure_ascii=False)
            assert "accepted_answers" not in body
            assert "accepted_transliterations" not in body

        # Вправи віддають лише id/type/prompt/hint.
        lesson = current.data["lesson"]
        for drill in lesson["drills"]:
            assert set(drill) == {"id", "type", "prompt", "hint", "transliteration"}
        assert lesson["live_mission"] == {"available": False}

    def test_known_word_is_not_downgraded(self):
        user = make_paired_user("alina", "uk")
        Vocabulary.objects.create(
            user=user,
            word_target="кава",
            word_native="ყავა",
            status=Vocabulary.Status.KNOWN,
        )
        self.client.force_authenticate(user)

        response = self.generate()

        assert response.status_code == 201, response.data
        existing = Vocabulary.objects.get(user=user, word_key="кава")
        assert existing.status == Vocabulary.Status.KNOWN

    def test_theme_failure_marks_lesson_failed(self):
        _, user, _ = make_pair()
        self.client.force_authenticate(user)

        with patch(
            "tutor.services.ai.mock.generate_theme", side_effect=AIError("down")
        ):
            response = self.generate()

        assert response.status_code == 201
        payload = self.client.get(CURRENT_URL).data["lesson"]
        assert payload["status"] == "failed"
        assert payload["error_code"] == "ai_failed"
        lesson = Lesson.objects.get(room=user.room)
        assert lesson.status == Lesson.Status.FAILED
        assert lesson.error_code == "ai_failed"

    def test_invalid_content_retries_once_then_fails(self):
        user = make_paired_user()
        self.client.force_authenticate(user)

        def generate_content(*, learner, **kwargs):
            content = ai_mock.generate_user_lesson(
                target_lang=learner["target_lang"], cefr_level=learner["cefr_level"],
            )
            if learner["id"] == str(user.pk):
                content["drills"].pop()
            return content, "mock"

        with patch(
            "tutor.services.ai.lessons.generate_user_lesson",
            side_effect=generate_content,
        ) as generate:
            response = self.generate()

        assert response.status_code == 201, response.data
        my_calls = [call.kwargs for call in generate.call_args_list if call.kwargs["learner"]["id"] == str(user.pk)]
        assert len(my_calls) == 2
        assert "3 вправи" in my_calls[1]["correction"]
        lesson = Lesson.objects.get(room=user.room)
        assert lesson.status == Lesson.Status.FAILED
        assert lesson.error_code == "content_invalid"

    def test_wrong_level_and_minutes_retry_with_errors(self):
        user = make_paired_user()
        self.client.force_authenticate(user)
        def generate_content(*, learner, correction, **kwargs):
            content = ai_mock.generate_user_lesson(
                target_lang=learner["target_lang"], cefr_level=learner["cefr_level"],
            )
            if learner["id"] == str(user.pk) and not correction:
                content.update(cefr_level="B1.0", estimated_minutes=99)
            return content, "mock"

        with patch(
            "tutor.services.ai.lessons.generate_user_lesson", side_effect=generate_content,
        ) as generate:
            response = self.generate()

        assert response.status_code == 201, response.data
        my_calls = [call.kwargs for call in generate.call_args_list if call.kwargs["learner"]["id"] == str(user.pk)]
        assert len(my_calls) == 2
        assert "cefr_level" in my_calls[1]["correction"]
        assert "estimated_minutes" in my_calls[1]["correction"]
        assert self.client.get(CURRENT_URL).data["lesson"]["estimated_minutes"] == 8

    def test_legacy_solo_is_hidden_and_does_not_block_a_pair(self):
        room, me, _ = make_pair()
        solo = Lesson.objects.create(room=room, solo_user=me, status=Lesson.Status.READY)
        LessonParticipant.objects.create(lesson=solo, user=me)
        Lesson.objects.filter(pk=solo.pk).update(created_at=timezone.now() - timedelta(days=8))
        self.client.force_authenticate(me)

        assert self.generate(solo=True).status_code == 400
        assert self.client.get(CURRENT_URL).data["lesson"] is None
        assert self.client.get(detail_url(solo.id)).status_code == 404
        pair = self.generate()
        assert pair.status_code == 201
        assert pair.data["id"] != str(solo.id)
        assert LessonParticipant.objects.filter(lesson=solo, user=me).exists()
        solo.refresh_from_db()
        assert solo.status == Lesson.Status.READY

    def test_both_participants_receive_the_same_dialogue_steps(self):
        _, user, _ = make_pair()
        self.client.force_authenticate(user)
        with patch(
            "tutor.services.ai.lessons.generate_user_lesson",
            wraps=lesson_service.ai_lessons.generate_user_lesson,
        ) as generate:
            response = self.generate()

        assert response.status_code == 201
        lesson = Lesson.objects.get(pk=response.data["id"], status=Lesson.Status.READY)
        shared_steps = lesson.shared_json["dialogue_steps"]
        assert len(shared_steps) == 3
        assert [call.kwargs["dialogue_steps"] for call in generate.call_args_list] == [shared_steps, shared_steps]
        shared_chat = lesson.shared_json["chat_dialogue"]
        assert [call.kwargs["chat_dialogue"] for call in generate.call_args_list] == [shared_chat, shared_chat]
        assert sorted(call.kwargs["advanced_chat"] for call in generate.call_args_list) == [False, True]
        assert sorted(call.kwargs["word_count"] for call in generate.call_args_list) == [4, 5]
        for part in lesson.participants.all():
            words = part.lesson_json["vocabulary"]
            assert any(word["example_target"].endswith("?") for word in words)

    def test_generation_rejects_grammar_rules_in_the_target_language(self):
        user = make_paired_user()
        self.client.force_authenticate(user)

        def generate_content(*, learner, correction, **kwargs):
            content = ai_mock.generate_user_lesson(
                target_lang=learner["target_lang"], cefr_level=learner["cefr_level"],
            )
            if learner["id"] == str(user.pk) and not correction:
                content["grammar"]["ideas"] = ["გამოიყენე ეს ფორმა."]
            return content, "mock"

        with patch("tutor.services.ai.lessons.generate_user_lesson", side_effect=generate_content) as generate:
            response = self.generate()

        assert response.status_code == 201
        corrections = [
            call.kwargs["correction"] for call in generate.call_args_list
            if call.kwargs["learner"]["id"] == str(user.pk)
        ]
        assert len(corrections) == 2 and "рідною мовою учня (uk)" in corrections[1]
        lesson = self.client.get(detail_url(response.data["id"])).data["lesson"]
        assert lesson["status"] == Lesson.Status.READY
        assert all(lesson_service._uses_teaching_script(rule, "uk") for rule in lesson["grammar"]["ideas"])

    def test_generation_returns_before_worker_runs(self):
        user = make_paired_user()
        self.client.force_authenticate(user)
        with patch.object(lesson_service, "_enqueue_generation") as enqueue:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(GENERATE_URL)
            assert response.status_code == 201
            assert response.data["status"] == "generating"
            enqueue.assert_called_once()
            assert self.client.get(CURRENT_URL).data["lesson"]["status"] == "generating"
        assert not LessonParticipant.objects.exists()
        assert not Vocabulary.objects.exists()


class LessonAccessTests(LessonAPITestCase):
    def test_current_is_empty_without_lesson(self):
        user = make_paired_user()
        self.client.force_authenticate(user)

        response = self.client.get(CURRENT_URL)

        assert response.status_code == 200
        assert response.data["lesson"] is None

    def test_current_returns_own_lesson(self):
        user = make_paired_user()
        self.client.force_authenticate(user)
        self.generate()

        response = self.client.get(CURRENT_URL)

        assert response.status_code == 200
        assert response.data["lesson"]["status"] == "ready"
        assert response.data["lesson"]["progress"]["total"] == 3

    def test_other_room_cannot_read_lesson(self):
        user = make_paired_user("alina")
        stranger = make_user("giorgi", "uk")
        self.client.force_authenticate(user)
        lesson_id = self.generate().data["id"]

        self.client.force_authenticate(stranger)

        assert self.client.get(detail_url(lesson_id)).status_code == 404
        assert (
            self.client.post(
                answer_url(lesson_id, "d1"), {"answer": "щось"}, format="json"
            ).status_code
            == 404
        )

    def test_answer_on_generating_lesson_is_rejected(self):
        user = make_paired_user()
        lesson = Lesson.objects.create(room=user.room, topic="", status=Lesson.Status.GENERATING)
        LessonParticipant.objects.create(lesson=lesson, user=user, level_before="A0.2")
        self.client.force_authenticate(user)

        response = self.client.post(
            answer_url(lesson.id, "d1"), {"answer": "щось"}, format="json"
        )

        assert response.status_code == 409
        assert response.data["code"] == "lesson_not_ready"

    def test_unknown_drill_is_not_found(self):
        user = make_paired_user()
        self.client.force_authenticate(user)
        lesson_id = self.generate().data["id"]

        response = self.client.post(
            answer_url(lesson_id, "d99"), {"answer": "щось"}, format="json"
        )

        assert response.status_code == 404
        assert response.data["code"] == "drill_not_found"

    def test_stale_generating_lesson_is_failed_on_current(self):
        user = make_paired_user()
        lesson = Lesson.objects.create(room=user.room, topic="", status=Lesson.Status.GENERATING)
        LessonParticipant.objects.create(lesson=lesson, user=user, level_before="A0.2")
        Lesson.objects.filter(pk=lesson.pk).update(
            created_at=timezone.now() - lesson_service.GENERATING_TIMEOUT - timedelta(seconds=1)
        )
        self.client.force_authenticate(user)

        response = self.client.get(CURRENT_URL)

        assert response.data["lesson"]["status"] == "failed"
        lesson.refresh_from_db()
        assert lesson.status == Lesson.Status.FAILED
        assert lesson.error_code == "generation_timeout"

    def test_old_unstarted_lesson_is_abandoned(self):
        user = make_paired_user()
        self.client.force_authenticate(user)
        lesson_id = self.generate().data["id"]
        Lesson.objects.filter(pk=lesson_id).update(
            created_at=timezone.now() - timedelta(days=8)
        )

        response = self.client.get(CURRENT_URL)

        assert response.data["lesson"] is None
        assert Lesson.objects.get(pk=lesson_id).status == Lesson.Status.ABANDONED

    def test_started_lesson_is_not_abandoned(self):
        user = make_paired_user()
        self.client.force_authenticate(user)
        lesson_id = self.generate().data["id"]
        self.client.post(answer_url(lesson_id, "d1"), {"answer": "я хочу каву"}, format="json")
        Lesson.objects.filter(pk=lesson_id).update(
            created_at=timezone.now() - timedelta(days=8)
        )

        response = self.client.get(CURRENT_URL)

        assert response.data["lesson"]["id"] == lesson_id
        assert Lesson.objects.get(pk=lesson_id).status == Lesson.Status.ACTIVE


class DrillAnswerTests(LessonAPITestCase):
    def setUp(self):
        self.user = make_paired_user("alina", "uk")
        self.client.force_authenticate(self.user)
        self.lesson_id = self.generate().data["id"]

    def answer(self, drill_id, text, practice_round=1):
        return self.client.post(
            answer_url(self.lesson_id, drill_id),
            {"answer": text, "practice_round": practice_round},
            format="json",
        )

    def test_local_correct_answer_does_not_call_ai(self):
        with patch(
            "tutor.services.ai.checks.evaluate_drill",
            side_effect=AssertionError("AI не має викликатися"),
        ):
            response = self.answer("d1", "Я хочу каву!")

        assert response.status_code == 200, response.data
        assert response.data["is_correct"] is True
        assert response.data["checked_by"] == "local"
        assert response.data["feedback"] == "სწორია!"
        assert response.data["progress"] == {"answered": 1, "correct": 1, "total": 3, "first_correct": 1, "first_points": 1}

        attempt = DrillAttempt.objects.get(participant__user=self.user)
        assert attempt.checked_by == DrillAttempt.CheckedBy.LOCAL
        assert attempt.is_correct is True

        lesson = Lesson.objects.get(pk=self.lesson_id)
        assert lesson.status == Lesson.Status.ACTIVE

    def test_transliteration_is_correct_for_half_points_in_both_directions(self):
        with patch(
            "tutor.services.ai.checks.evaluate_drill",
            side_effect=AssertionError("Recognized Latin spelling should match locally"),
        ):
            first = self.answer("d1", "Ya khochu kavu!")
            second = self.answer("d2", "меню")
            third = self.answer("d3", "ts'qali")
        assert first.data["is_correct"] and first.data["points"] == 0.5
        assert second.data["is_correct"] and second.data["points"] == 1
        assert third.data["is_correct"] and third.data["points"] == 0.5
        assert third.data["progress"]["first_correct"] == 3
        assert third.data["progress"]["first_points"] == 2
        reloaded = self.client.get(detail_url(self.lesson_id)).data["lesson"]
        assert reloaded["progress"]["first_points"] == 2
        assert reloaded["attempts"]["d3"]["points"] == 0.5

    @override_settings(AI_ENABLED=True, AI_MOCK=False)
    def test_gemini_decides_approximate_transliteration_and_points(self):
        correct = {"is_correct": True, "feedback": "სწორია!", "corrected_version": ""}
        wrong = {"is_correct": False, "feedback": "აზრი შეიცვალა.", "corrected_version": "я хочу каву"}
        with patch(
            "tutor.services.ai.client.generate_json",
            side_effect=[(correct, "test"), (correct, "test"), (wrong, "test")],
        ) as evaluate:
            first = self.answer("d1", "ya khochu kvau")
            second = self.answer("d3", "tsqalli")
            wrong_answer = self.answer("d1", "ya ne khochu kavu")

        assert evaluate.call_count == 3
        assert "Очікувана мова відповіді: українська" in evaluate.call_args_list[0].args[0]
        assert "Очікувана мова відповіді: грузинська" in evaluate.call_args_list[1].args[0]
        for response in (first, second):
            assert response.status_code == 200
            assert response.data["checked_by"] == "ai"
            assert response.data["is_correct"] and response.data["points"] == 0.5
        assert second.data["progress"]["first_points"] == 1
        assert wrong_answer.data["checked_by"] == "ai"
        assert not wrong_answer.data["is_correct"] and wrong_answer.data["points"] == 0

    def test_replaying_preserves_first_round_and_scores_new_round(self):
        endpoint = f"/api/v1/lessons/{self.lesson_id}/replay/"
        self.answer("d1", "Ya khochu kavu")
        assert self.client.post(endpoint).status_code == 409
        self.answer("d2", "меню")
        self.answer("d3", "წყალი")
        first_completed_at = LessonParticipant.objects.get(lesson_id=self.lesson_id, user=self.user).training_completed_at

        for _ in range(2):
            restarted = self.client.post(endpoint, {"practice_round": 1}, format="json")
            assert restarted.status_code == 200
            lesson = restarted.data["lesson"]
            assert lesson["practice_round"] == 2
            assert lesson["attempts"] == {}
            assert lesson["progress"]["first_points"] == 0
            assert not lesson["training_completed"]

        assert self.answer("d1", "я хочу каву").data["code"] == "practice_round_changed"
        second_round = self.answer("d1", "я хочу каву", practice_round=2)
        assert second_round.data["points"] == 1
        assert second_round.data["progress"]["answered"] == 1
        assert not second_round.data["training_completed"]
        participant = LessonParticipant.objects.get(lesson_id=self.lesson_id, user=self.user)
        assert participant.attempts.filter(practice_round=1).count() == 3
        assert participant.attempts.filter(practice_round=2).count() == 1
        assert participant.training_completed_at == first_completed_at
        assert LessonParticipant.objects.get(lesson_id=self.lesson_id, user=self.user.partner).practice_round == 1

    def test_wrong_answer_uses_ai_fallback(self):
        response = self.answer("d1", "щось зовсім інше")

        assert response.status_code == 200, response.data
        assert response.data["is_correct"] is False
        assert response.data["checked_by"] == "ai"
        assert response.data["corrected_version"]
        assert response.data["progress"]["correct"] == 0

        attempt = DrillAttempt.objects.get(participant__user=self.user)
        assert attempt.checked_by == DrillAttempt.CheckedBy.AI

    def test_training_completes_after_three_correct_drills(self):
        assert self.answer("d1", "я хочу каву").data["training_completed"] is False
        assert self.answer("d2", "меню").data["training_completed"] is False
        last = self.answer("d3", "წყალი")

        assert last.data["training_completed"] is True
        assert last.data["progress"] == {"answered": 3, "correct": 3, "total": 3, "first_correct": 3, "first_points": 3}

        participant = LessonParticipant.objects.get(
            lesson_id=self.lesson_id, user=self.user
        )
        assert participant.training_completed_at is not None
        # Етап 3 не завершує урок: місія й підтвердження — Етап 4.
        assert participant.is_completed is False
        assert Lesson.objects.get(pk=self.lesson_id).status == Lesson.Status.ACTIVE

    def test_summary_counts_first_attempts_and_allows_mistakes(self):
        self.answer("d1", "інша відповідь")
        self.answer("d1", "я хочу каву")
        wrong = self.answer("d2", "неправильно")
        last = self.answer("d3", "წყალი")

        assert last.data["training_completed"] is True
        assert last.data["progress"]["first_correct"] == 1
        assert last.data["progress"]["correct"] == 2
        lesson = self.client.get(CURRENT_URL).data["lesson"]
        assert lesson["attempts"]["d2"]["corrected_version"] == wrong.data["corrected_version"]
        assert lesson["status"] == "active"

    def test_attempts_help_resume_after_reload(self):
        self.answer("d1", "я хочу каву")

        response = self.client.get(CURRENT_URL)

        lesson = response.data["lesson"]
        assert lesson["progress"]["answered"] == 1
        assert lesson["attempts"]["d1"]["is_correct"] is True
        assert "accepted_answers" not in json.dumps(lesson, ensure_ascii=False)

    def test_native_language_is_used_even_with_english_preference(self):
        self.user.explanation_lang = "en"
        self.user.save(update_fields=["explanation_lang"])
        lesson = self.client.get(detail_url(self.lesson_id)).data["lesson"]
        assert "როგორ" in lesson["grammar"]["title"]
        assert "დააკვირდი" in lesson["drills"][0]["hint"]
        assert "დაბოლოება" in lesson["grammar"]["examples"][0]["note"]
        answer = self.answer("d1", "я хочу каву").data
        assert answer["feedback"] == "სწორია!"
        assert "დაბოლოებას" in answer["explanation"]

    def test_explanations_are_generated_with_the_lesson(self):
        lesson = self.client.get(detail_url(self.lesson_id)).data["lesson"]
        assert "teaching_update_available" not in lesson
        assert all(example["note"] for example in lesson["grammar"]["examples"])
        assert self.client.post(f"/api/v1/lessons/{self.lesson_id}/teaching/").status_code == 404

    def test_answer_validation(self):
        assert self.answer("d1", "   ").status_code == 400
        assert self.answer("d1", "x" * 501).status_code == 400

    def test_ai_check_failure_returns_502_and_keeps_no_attempt(self):
        with patch(
            "tutor.services.ai.checks.evaluate_drill", side_effect=AIError("down")
        ):
            response = self.answer("d1", "щось зовсім інше")

        assert response.status_code == 502
        assert response.data["code"] == "ai_failed"
        assert DrillAttempt.objects.filter(participant__user=self.user).count() == 0

    def test_ai_fallback_throttle(self):
        with patch("tutor.services.checks.allow_ai", return_value=False):
            response = self.answer("d1", "щось зовсім інше")

        assert response.status_code == 429
        assert response.data["code"] == "check_throttled"
        assert DrillAttempt.objects.filter(participant__user=self.user).count() == 0

    def test_same_wrong_answer_is_cached(self):
        with patch(
            "tutor.services.ai.checks.evaluate_drill",
            return_value=({"is_correct": False, "feedback": "Спробуй ще", "corrected_version": "я хочу каву"}, "mock"),
        ) as evaluate:
            first = self.answer("d1", "щось зовсім інше")
            second = self.answer("d1", "Щось зовсім інше!")
        assert evaluate.call_count == 1

        assert first.status_code == 200
        assert second.status_code == 200
        assert first.data["is_correct"] == second.data["is_correct"]


class AnswerNormalizationTests(APITestCase):
    def test_normalize(self):
        assert check_service.normalize_answer("  Привіт!!! ") == "привіт"
        assert check_service.normalize_answer("Я хочу каву…") == "я хочу каву"
        assert check_service.normalize_answer("წყალი,") == "წყალი"
        assert check_service.normalize_answer("п’ять") == "п'ять"
        assert check_service.normalize_answer("п' ять") == "п'ять"

    def test_levenshtein_and_local_match(self):
        drill = {"accepted_answers": ["я хочу каву", "хочу каву"]}

        assert check_service.local_match(drill, "Я хочу каву!", "uk") is not None
        assert check_service.local_match(drill, "я хочу каву", "uk") is not None
        assert check_service.local_match(drill, "я хачу каву", "uk") is not None
        assert check_service.local_match(drill, "меню", "uk") is None
        assert check_service.levenshtein("кава", "кава") == 0
        assert check_service.levenshtein("кава", "кова") == 1

    def test_legacy_drills_offer_local_transliteration_without_ai(self):
        assert check_service.local_match({"accepted_answers": ["я хочу каву"]}, "ya khochu kavu", "uk")
        assert check_service.local_match({"accepted_answers": ["მე მინდა ყავა"]}, "me minda kava", "ka")
        assert not check_service.local_match({"accepted_answers": ["წყალი"]}, "water", "ka")

    def test_only_normalized_exact_transliteration_is_accepted_locally(self):
        drill = {"accepted_answers": ["მე მინდა ყავა"]}
        assert not check_service.local_match(drill, "me mindda qvaa", "ka")
        assert not check_service.local_match(drill, "me-mindaqava", "ka")
        assert check_service.local_match(drill, "me-minda qava", "ka")
        assert check_service.local_match(drill, "me minda qáva", "ka")
        assert not check_service.local_match(drill, "me ar minda qava", "ka")
        assert not check_service.local_match(drill, "me ginda qava", "ka")
        assert not check_service.local_match(drill, "me minda qovo", "ka")
        assert not check_service.local_match({"accepted_answers": ["так"]}, "tay", "uk")

    def test_word_count_by_level(self):
        assert word_count_for_level("A0.0") == 4
        assert word_count_for_level("A1.9") == 4
        assert word_count_for_level("A2.0") == 5
        assert word_count_for_level("B1.0") == 6
        assert word_count_for_level("C1.9") == 6
