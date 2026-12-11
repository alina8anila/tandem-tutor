from unittest.mock import patch

from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from tutor.models import CalibrationSession, Room, Vocabulary, normalize_word
from tutor.services import adaptive_calibration
from tutor.services.ai.client import AIError

PASSWORD = "Str0ngPass!123"
SURVEY_URL = "/api/v1/onboarding/survey/"
START_URL = "/api/v1/calibration/start/"


def detail_url(session_id):
    return f"/api/v1/calibration/{session_id}/"


def answer_url(session_id):
    return f"/api/v1/calibration/{session_id}/answer/"


def restart_url(session_id):
    return f"/api/v1/calibration/{session_id}/restart/"


def make_user(
    username="alina",
    target_lang="ka",
    *,
    survey=True,
    calibrated=False,
    script_literacy="fluent",
):
    native = "uk" if target_lang == "ka" else "ka"
    room = Room.objects.create(lang_a=target_lang, lang_b=native)
    return User.objects.create_user(
        username=username,
        password=PASSWORD,
        display_name=username.title(),
        room=room,
        target_lang=target_lang,
        native_lang=native,
        explanation_lang=native,
        script_literacy=script_literacy,
        survey_completed_at=timezone.now() if survey else None,
        is_calibrated=calibrated,
    )


class SurveyApiTests(APITestCase):
    def setUp(self):
        self.user = make_user(target_lang="ka", survey=False)

    def test_survey_requires_auth(self):
        assert self.client.post(SURVEY_URL, {"script_literacy": "some"}).status_code == 401

    def test_survey_sets_literacy_and_timestamp(self):
        self.client.force_authenticate(self.user)

        response = self.client.post(
            SURVEY_URL,
            {"script_literacy": "some", "explanation_lang": "en"},
            format="json",
        )

        assert response.status_code == 200, response.data
        self.user.refresh_from_db()
        assert self.user.script_literacy == "some"
        assert self.user.explanation_lang == "en"
        assert self.user.survey_completed_at is not None
        assert response.data["next_screen"] == "calibration"

    def test_explanation_lang_defaults_to_native(self):
        self.client.force_authenticate(self.user)

        response = self.client.post(
            SURVEY_URL, {"script_literacy": "none"}, format="json"
        )

        assert response.status_code == 200
        self.user.refresh_from_db()
        assert self.user.explanation_lang == "uk"

    def test_invalid_literacy(self):
        self.client.force_authenticate(self.user)

        response = self.client.post(
            SURVEY_URL, {"script_literacy": "expert"}, format="json"
        )

        assert response.status_code == 400
        assert "script_literacy" in response.data

    def test_language_cannot_be_changed_via_survey(self):
        self.client.force_authenticate(self.user)

        self.client.post(
            SURVEY_URL,
            {"script_literacy": "some", "target_lang": "uk"},
            format="json",
        )

        self.user.refresh_from_db()
        assert self.user.target_lang == "ka"


class CalibrationStartTests(APITestCase):
    def test_start_requires_survey(self):
        user = make_user(survey=False)
        self.client.force_authenticate(user)

        response = self.client.post(START_URL)

        assert response.status_code == 400
        assert "анкет" in response.data["detail"].lower()

    def test_start_creates_session_and_is_idempotent(self):
        user = make_user()
        self.client.force_authenticate(user)

        first = self.client.post(START_URL)
        second = self.client.post(START_URL)

        assert first.status_code == 201, first.data
        assert second.status_code == 200, second.data
        assert first.data["id"] == second.data["id"]
        assert first.data["status"] == "in_progress"
        assert first.data["step"] == 1
        assert first.data["prompt"]["kind"] == "topics"
        assert first.data["prompt"]["fields"] == 1
        assert first.data["progress"] == {"current": 1, "total": 7}
        assert CalibrationSession.objects.filter(user=user).count() == 1

    def test_untouched_legacy_session_upgrades_to_cal_v3(self):
        user = make_user()
        old = CalibrationSession.objects.create(user=user, prompt_version="cal-v1")
        self.client.force_authenticate(user)

        response = self.client.post(START_URL)

        assert response.status_code == 200
        assert response.data["id"] == str(old.pk)
        assert response.data["adaptive"] is True
        assert response.data["progress"]["total"] == 7
        assert response.data["prompt"]["kind"] == "topics"
        old.refresh_from_db()
        assert old.prompt_version == "cal-v3"

    def test_georgian_calibration_uses_native_language_with_legacy_english_preference(self):
        user = make_user(target_lang="uk")
        user.explanation_lang = "en"
        user.save(update_fields=["explanation_lang"])
        self.client.force_authenticate(user)

        started = self.client.post(START_URL)
        assert "დაწერე" in started.data["prompt"]["text"]
        assert "გამოცდა" in started.data["intro"]
        url = answer_url(started.data["id"])

        with patch(
            "tutor.services.calibration.ai_calibration.evaluate",
            return_value=({
                "cefr_level": "A0.2",
                "known_words": [],
                "starting_focus": "ძირითადი სიტყვები",
                "recommended_topic": "მისალმება",
                "placement_notes": "English placement notes",
            }, "test"),
        ) as evaluate:
            self.client.post(
                url, {"step": 1, "topics": ["მოგზაურობა"], "answers": []}, format="json"
            )
            self.client.post(url, {"step": 2, "answers": ["gamarjoba"]}, format="json")
            for step in range(3, 8):
                done = self.client.post(
                    url, {"step": step, "answers": [""]}, format="json"
                )

        assert done.status_code == 200, done.data
        result = done.data["session"]["result"]
        assert evaluate.call_args.kwargs["explanation_lang"] == "ka"
        assert "ძირითადი სიტყვები" in result["starting_focus"]
        assert "მისალმება" in result["recommended_topic"]
        assert result["placement_notes"] == ""

    def test_other_user_session_is_hidden(self):
        owner = make_user("alina")
        stranger = make_user("giorgi", "uk")
        self.client.force_authenticate(owner)
        session_id = self.client.post(START_URL).data["id"]

        self.client.force_authenticate(stranger)

        assert self.client.get(detail_url(session_id)).status_code == 404
        assert (
            self.client.post(answer_url(session_id), {"answers": ["x"]}, format="json").status_code
            == 404
        )


class LegacyCalibrationFlowTests(APITestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_authenticate(self.user)
        self.session_id = str(CalibrationSession.objects.create(user=self.user, prompt_version="cal-v1").pk)

    def answer(self, answers):
        return self.client.post(
            answer_url(self.session_id), {"answers": answers}, format="json"
        )

    def test_full_flow_creates_profile_and_vocabulary(self):
        step2 = self.answer(["გამარჯობა, მადლობა"])
        assert step2.status_code == 200, step2.data
        session = step2.data["session"]
        assert session["step"] == 2
        assert len(session["phrases"]) == 2
        assert session["phrases"][0]["translation"]

        step3 = self.answer(["Як справи?", "Що ти плануєш ввечері?"])
        assert step3.status_code == 200, step3.data
        assert step3.data["session"]["step"] == 3
        assert step3.data["session"]["source"]["text"] == "Я йду додому."

        done = self.answer(["მე სახლში მივდივარ"])
        assert done.status_code == 200, done.data
        session_data = done.data["session"]

        assert session_data["status"] == "completed"
        assert session_data["prompt"] is None
        assert session_data["result"]["cefr_level"] == "A0.3"
        assert done.data["user"]["is_calibrated"] is True

        self.user.refresh_from_db()
        assert self.user.is_calibrated is True
        assert self.user.cefr_level == "A0.3"
        assert self.user.starting_focus
        assert self.user.recommended_topic
        assert self.user.level_updated_at is not None

        words = Vocabulary.objects.filter(user=self.user)
        assert words.count() == 2
        assert set(words.values_list("status", flat=True)) == {"known"}
        assert set(words.values_list("source", flat=True)) == {"calibration"}
        assert {"გამარჯობა", "მადლობა"} == set(words.values_list("word_target", flat=True))

    def test_all_steps_skipped_builds_local_profile_without_ai(self):
        with patch(
            "tutor.services.ai.client.generate_json",
            side_effect=AssertionError("AI не має викликатися"),
        ):
            self.answer([""])

        self.answer(["", ""])
        done = self.answer([""])

        assert done.status_code == 200, done.data
        result = done.data["session"]["result"]
        assert result["cefr_level"] == "A0.0"
        assert result["known_words"] == []
        assert Vocabulary.objects.filter(user=self.user).count() == 0

    def test_level_is_clamped_to_b1(self):
        with patch(
            "tutor.services.ai.mock.evaluate",
            return_value={
                "cefr_level": "C1.9",
                "known_words": [],
                "starting_focus": "focus",
                "recommended_topic": "topic",
                "placement_notes": "",
            },
        ):
            self.answer(["щось"])
            self.answer(["a", "b"])
            done = self.answer(["c"])

        assert done.status_code == 200, done.data
        assert done.data["session"]["result"]["cefr_level"] == "B1.0"
        self.user.refresh_from_db()
        assert self.user.cefr_level == "B1.0"

    def test_invalid_ai_level_falls_back_to_a0(self):
        with patch(
            "tutor.services.ai.mock.evaluate",
            return_value={
                "cefr_level": "Z9.9",
                "known_words": [],
                "starting_focus": "",
                "recommended_topic": "",
                "placement_notes": "",
            },
        ):
            self.answer(["щось"])
            self.answer(["a", "b"])
            done = self.answer(["c"])

        result = done.data["session"]["result"]
        assert result["cefr_level"] == "A0.0"
        assert result["starting_focus"]

    def test_known_words_do_not_overwrite_learning_words(self):
        existing = Vocabulary.objects.create(
            user=self.user,
            word_target="Привіт!",
            word_native="გამარჯობა",
            status=Vocabulary.Status.LEARNING,
        )
        assert existing.word_key == "привіт"

        with patch(
            "tutor.services.ai.mock.evaluate",
            return_value={
                "cefr_level": "A0.2",
                "known_words": [
                    {"word_target": "привіт", "word_native": "duplicate", "transliteration": ""},
                    {"word_target": "Привіт", "word_native": "", "transliteration": ""},
                ],
                "starting_focus": "focus",
                "recommended_topic": "topic",
                "placement_notes": "",
            },
        ):
            self.answer(["щось"])
            self.answer(["a", "b"])
            self.answer(["c"])

        existing.refresh_from_db()
        assert existing.status == Vocabulary.Status.LEARNING
        assert existing.word_native == "გამარჯობა"
        assert Vocabulary.objects.filter(user=self.user, word_key="привіт").count() == 1

    def test_resume_returns_current_step_with_phrases(self):
        self.answer(["გამარჯობა"])

        resumed = self.client.post(START_URL)

        assert resumed.status_code == 200
        assert resumed.data["id"] == self.session_id
        assert resumed.data["step"] == 2
        assert len(resumed.data["phrases"]) == 2

    def test_legacy_session_can_revise_saved_translations_and_finish(self):
        self.answer([""])
        self.answer(["a", "b"])
        resumed = self.client.get(detail_url(self.session_id)).data

        revised = self.client.post(answer_url(self.session_id), {
            "step": 2, "answers": ["c", "d"], "revise": True, "revision": resumed["revision"],
        }, format="json")

        assert revised.status_code == 200
        assert revised.data["session"]["progress"] == {"current": 3, "total": 3}
        assert revised.data["session"]["review"][1]["answers"] == ["c", "d"]
        assert self.answer(["e"]).data["session"]["status"] == "completed"
        assert CalibrationSession.objects.get(pk=self.session_id).answers[-1]["answers"] == ["e"]

    def test_restart_resets_session(self):
        self.answer(["გამარჯობა"])

        response = self.client.post(restart_url(self.session_id))

        assert response.status_code == 200
        assert response.data["step"] == 1
        assert response.data["phrases"] == []
        session = CalibrationSession.objects.get(id=self.session_id)
        assert session.answers == []
        assert session.questions == []

    def test_completed_session_cannot_be_answered_or_restarted(self):
        self.answer(["ა"])
        self.answer(["a", "b"])
        self.answer(["c"])

        again = self.answer(["d"])
        restart = self.client.post(restart_url(self.session_id))

        assert again.status_code == 400
        assert restart.status_code == 400

    def test_answer_validation(self):
        too_long = self.answer(["x" * 2001])
        assert too_long.status_code == 400

        self.answer(["a"])
        wrong_count = self.answer(["only one"])
        assert wrong_count.status_code == 400

        not_list = self.client.post(
            answer_url(self.session_id), {"answers": "text"}, format="json"
        )
        assert not_list.status_code == 400

    def test_ai_failure_marks_session_failed(self):
        with self.settings(AI_MOCK=False, AI_ENABLED=True):
            with patch(
                "tutor.services.ai.client.generate_json", side_effect=AIError("down")
            ):
                self.answer(["გამარჯობა"])
                self.answer(["a", "b"])
                failed = self.answer(["c"])

        assert failed.status_code == 502
        assert failed.data["code"] == "ai_failed"
        session = CalibrationSession.objects.get(id=self.session_id)
        assert session.status == CalibrationSession.Status.FAILED
        self.user.refresh_from_db()
        assert self.user.is_calibrated is False


class AdaptiveCalibrationFlowTests(APITestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_authenticate(self.user)
        self.session = self.client.post(START_URL).data
        self.id = self.session["id"]

    def submit(self, step, answers, **extra):
        response = self.client.post(
            answer_url(self.id),
            {"step": step, "answers": answers, **extra},
            format="json",
        )
        if response.status_code == 200:
            self.session = response.data["session"]
        return response

    def answer(self, value, step=None):
        return self.submit(step or self.session["step"], [value])

    def begin(self, topics=("Подорожі",), words=""):
        self.submit(1, ["\n".join(topics)], topics=list(topics))
        return self.submit(2, [words])

    def test_correct_answers_advance_and_reach_a2_from_reading_and_writing(self):
        assert self.session["progress"] == {"current": 1, "total": 7}
        assert self.session["prompt"]["kind"] == "topics"

        self.begin(words="გამარჯობა")
        assert self.session["step"] == 3
        assert self.session["prompt"]["difficulty"] == "A0"
        assert self.session["prompt"]["direction"] == "translate_to_native"
        assert self.session["phrases"][0]["text"] == "როგორ ხარ?"
        assert "translation" not in self.session["phrases"][0]

        self.answer("Як справи?")
        assert self.session["prompt"]["difficulty"] == "A1"
        assert self.session["prompt"]["direction"] == "translate_to_target"
        assert self.session["source"] == {"text": "Я живу в Тбілісі й працюю в кафе."}

        self.answer("მე თბილისში ვცხოვრობ და კაფეში ვმუშაობ.")
        assert self.session["prompt"]["difficulty"] == "A2"
        assert self.session["prompt"]["direction"] == "translate_to_native"

        self.answer(
            "Поїзд відправляється о шостій, тому нам треба прийти на вокзал раніше."
        )
        assert self.session["prompt"]["direction"] == "translate_to_target"
        self.answer("გუშინ მაღაზიაში ვერ წავედი, ამიტომ პურს დღეს ვიყიდი.")
        response = self.answer(
            "Якщо завтра буде гарна погода, зустрінемося біля парку після роботи."
        )

        assert response.status_code == 200, response.data
        assert self.session["status"] == "completed"
        assert self.session["result"]["cefr_level"] == "A2.0"
        assert response.data["user"]["cefr_level"] == "A2.0"
        self.user.refresh_from_db()
        assert self.user.cefr_level == "A2.0"
        assert Vocabulary.objects.filter(user=self.user, word_target="გამარჯობა").exists()

    def test_wrong_a2_answer_returns_to_a1_and_can_place_at_a1(self):
        self.begin(words="")
        self.answer("")
        self.answer("წყალი მინდა.")
        self.answer("Я живу в Тбілісі й працюю в кафе.")
        assert self.session["prompt"]["difficulty"] == "A2"
        self.answer("не знаю")
        assert self.session["prompt"]["difficulty"] == "A1"
        assert self.session["prompt"]["direction"] == "translate_to_target"
        self.answer("ხვალ დილით სამსახურში მივდივარ.")

        assert self.session["status"] == "completed"
        assert self.session["result"]["cefr_level"] == "A1.0"

    def test_two_harder_answers_and_a_basic_answer_in_other_direction_reach_a1(self):
        self.begin(words="")
        for answer in ("", "წყალი მინდა.", "Я живу в Тбілісі й працюю в кафе.", "не знаю", "ხვალ დილით სამსახურში მივდივარ."):
            assert self.answer(answer).status_code == 200

        result = self.session["result"]
        assert result["cefr_level"] == "A1.0"
        assert [probe["correct"] for probe in result["probes"]] == [None, True, True, False, True]

    def test_words_keep_every_entry_and_ai_restores_original_script(self):
        self.begin(topics=["Подорожі"], words="gamarjoba\nsad aris kafe, madloba")
        with patch("tutor.services.calibration.ai_calibration.evaluate", return_value=({
            "cefr_level": "A0.0",
            "known_words": [
                {"original": "gamarjoba", "word_target": "გამარჯობა", "word_native": "привіт", "transliteration": "gamarjoba"},
                {"original": "sad aris kafe", "word_target": "სად არის კაფე", "word_native": "де кафе", "transliteration": "sad aris kafe"},
                {"original": "madloba", "word_target": "მადლობა", "word_native": "дякую", "transliteration": "madloba"},
            ],
            "starting_focus": "",
            "recommended_topic": "",
            "placement_notes": "",
        }, "test")):
            for _ in range(5):
                assert self.answer("").status_code == 200

        words = self.session["result"]["known_words"]
        assert [word["word_target"] for word in words] == ["გამარჯობა", "სად არის კაფე", "მადლობა"]
        assert [word["word_native"] for word in words] == ["привіт", "де кафе", "дякую"]
        assert Vocabulary.objects.filter(user=self.user, status=Vocabulary.Status.KNOWN).count() == 3

    def test_words_accept_cyrillic_transliteration(self):
        self.begin(topics=[], words="гамарджоба, мадлоба")
        with patch("tutor.services.calibration.ai_calibration.evaluate", return_value=({
            "cefr_level": "A0.5",
            "known_words": [
                {"original": "гамарджоба", "word_target": "გამარჯობა", "word_native": "привіт"},
                {"original": "мадлоба", "word_target": "მადლობა", "word_native": "дякую"},
            ],
            "starting_focus": "",
            "recommended_topic": "",
            "placement_notes": "",
        }, "test")):
            for _ in range(5):
                assert self.answer("").status_code == 200

        words = self.session["result"]["known_words"]
        assert [word["word_target"] for word in words] == ["გამარჯობა", "მადლობა"]
        assert [word["word_native"] for word in words] == ["привіт", "дякую"]

    def test_words_are_saved_when_ai_is_unavailable(self):
        self.begin(topics=[], words="გამარჯობა, მადლობა")
        with patch("tutor.services.calibration.ai_calibration.evaluate", side_effect=AIError("down")):
            for _ in range(5):
                assert self.answer("").status_code == 200

        assert {word["word_target"] for word in self.session["result"]["known_words"]} == {"გამარჯობა", "მადლობა"}

    def test_duplicate_answer_after_reload_does_not_skip_a_question(self):
        self.begin(topics=[], words="")
        self.answer("")
        resumed = self.client.get(detail_url(self.id))
        assert resumed.data["step"] == 4
        assert resumed.data["prompt"]["difficulty"] == "A0"

        assert self.answer("", step=3).status_code == 200
        assert self.session["step"] == 4
        assert self.answer("відповідь з іншої вкладки", step=3).status_code == 409
        assert len(CalibrationSession.objects.get(pk=self.id).answers) == 3

    def test_review_returns_saved_questions_and_edits_rebuild_the_adaptive_path(self):
        self.begin(topics=["Подорожі"], words="gamarjoba")
        self.answer("")
        self.answer("წყალი მინდა.")
        resumed = self.client.get(detail_url(self.id)).data
        assert resumed["step"] == 5
        assert [item["step"] for item in resumed["review"]] == [1, 2, 3, 4]
        assert resumed["review"][2]["answers"] == [""]
        assert "translation" not in resumed["review"][2]["phrases"][0]
        assert resumed["review"][3]["source"] == {"text": "Я хочу води."}

        unchanged = {"step": 3, "answers": [""], "revise": True, "revision": resumed["revision"]}
        response = self.client.post(answer_url(self.id), unchanged, format="json")
        assert response.status_code == 200
        assert response.data["session"]["revision"] == resumed["revision"]

        changed = {**unchanged, "answers": ["Як справи?"]}
        response = self.client.post(answer_url(self.id), changed, format="json")
        assert response.status_code == 200
        updated = response.data["session"]
        assert updated["step"] == 4
        assert updated["prompt"]["difficulty"] == "A1"
        assert updated["prompt"]["direction"] == "translate_to_target"
        assert updated["source"] == {"text": "Я живу в Тбілісі й працюю в кафе."}
        assert [item["answers"] for item in updated["review"]] == [["Подорожі"], ["gamarjoba"], ["Як справи?"]]
        assert self.client.post(answer_url(self.id), unchanged, format="json").status_code == 409

    def test_old_version_with_adaptive_questions_keeps_six_step_progress(self):
        self.begin(topics=[], words="")
        self.answer("")
        self.answer("")
        CalibrationSession.objects.filter(pk=self.id).update(prompt_version="cal-v2")

        resumed = self.client.get(detail_url(self.id)).data
        assert resumed["adaptive"] is True
        assert resumed["progress"] == {"current": 5, "total": 6}

        assert self.answer("").status_code == 200
        assert self.answer("").status_code == 200
        assert self.session["status"] == "completed"

    def test_grading_failure_keeps_same_question_and_uses_ai_when_retried(self):
        self.begin(topics=[], words="")
        with patch("tutor.services.ai.checks.evaluate_drill", side_effect=AIError("down")):
            failed = self.answer("Як ти?")
        assert failed.status_code == 502
        assert self.client.get(detail_url(self.id)).data["step"] == 3

        with patch(
            "tutor.services.ai.checks.evaluate_drill",
            return_value=({"is_correct": True}, "test"),
        ) as evaluate:
            response = self.answer("Як ти?")
        assert response.status_code == 200
        assert evaluate.call_args.kwargs["placement_probe"] is True
        assert self.session["prompt"]["difficulty"] == "A1"

    def test_transliteration_is_graded_locally_and_omitted_from_the_summary_request(self):
        self.begin()
        with patch("tutor.services.ai.checks.evaluate_drill", side_effect=AssertionError("Unexpected AI call")):
            assert self.answer("yak spravyy").status_code == 200
            assert self.session["prompt"]["difficulty"] == "A1"
            assert self.answer("not this answer").status_code == 200
            assert self.session["prompt"]["difficulty"] == "A0"
            self.answer("")
            self.answer("")
            with patch("tutor.services.calibration.ai_calibration.evaluate", return_value=({}, "test")) as evaluate:
                assert self.answer("").status_code == 200

        assert evaluate.call_args.kwargs["answers_by_step"][1] == ["Подорожі"]
        assert evaluate.call_args.kwargs["answers_by_step"][2] == [""]
        assert evaluate.call_args.kwargs["transcript"][0] == {
            "band": 0, "direction": "translate_to_native", "correct": True,
        }
        assert all("answer" not in item for item in evaluate.call_args.kwargs["transcript"])

    def test_transliteration_without_original_script_uses_no_gemini_requests(self):
        self.begin(topics=[], words="")
        with (
            patch("tutor.services.ai.checks.evaluate_drill", side_effect=AssertionError("Unexpected AI grading")),
            patch("tutor.services.calibration.ai_calibration.evaluate", side_effect=AssertionError("Unexpected AI summary")),
        ):
            self.answer("yak spravy")
            for _ in range(4):
                assert self.answer("").status_code == 200
        assert self.session["result"]["cefr_level"] == "A0.5"

    def test_skipping_never_advances_band_and_does_not_need_ai(self):
        self.begin(topics=[], words="")
        with patch("tutor.services.ai.client.generate_json", side_effect=AssertionError("Unexpected AI call")):
            for index in range(5):
                assert self.answer("").status_code == 200
                if index < 4:
                    assert self.session["prompt"]["difficulty"] == "A0"
        assert self.session["result"]["cefr_level"] == "A0.0"


class MockGradingTests(APITestCase):
    """Мок має зараховувати рівнозначний переклад, а не валити все підряд."""

    def setUp(self):
        self.user = make_user(target_lang="uk", script_literacy="fluent")
        self.question = {
            "direction": "translate_to_target",
            "text": "მე თბილისში ვცხოვრობ და კაფეში ვმუშაობ.",
            "translation": "Я живу в Тбілісі й працюю в кафе.",
            "answer_transliteration": "ya zhyvu v tbilisi i pratsiuiu v kafe.",
        }

    def test_equivalent_synonym_is_accepted(self):
        assert adaptive_calibration.grade(
            self.user, self.question, "Я живу в Тбілісі та працюю в кафе."
        ) is True

    def test_changed_negation_is_rejected(self):
        assert adaptive_calibration.grade(
            self.user, self.question, "Я не живу в Тбілісі й не працюю в кафе."
        ) is False

    def test_unrelated_answer_is_rejected(self):
        assert adaptive_calibration.grade(self.user, self.question, "зовсім інше") is False


class TopicsStepTests(APITestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_authenticate(self.user)
        self.session = self.client.post(START_URL).data
        self.id = self.session["id"]

    def answer(self, value):
        response = self.client.post(
            answer_url(self.id),
            {"step": self.session["step"], "answers": [value]},
            format="json",
        )
        if response.status_code == 200:
            self.session = response.data["session"]
        return response

    def test_topics_are_split_deduplicated_and_passed_to_ai(self):
        response = self.client.post(
            answer_url(self.id),
            {"step": 1, "answers": [""], "topics": ["Подорожі, Плани\nПодорожі", "Їжа"]},
            format="json",
        )
        assert response.status_code == 200, response.data
        session = response.data["session"]
        assert session["review"][0]["answers"] == ["Подорожі", "Плани", "Їжа"]
        assert session["prompt"]["kind"] == "known_words"
        self.session = session

        self.answer("")
        with patch("tutor.services.calibration.ai_calibration.evaluate", return_value=({
            "cefr_level": "A0.0",
            "known_words": [],
            "starting_focus": "",
            "recommended_topic": "",
            "placement_notes": "",
        }, "test")) as evaluate:
            for _ in range(5):
                assert self.answer("").status_code == 200

        assert evaluate.call_args.kwargs["topics"] == ["Подорожі", "Плани", "Їжа"]


class NoneLiteracyCalibrationTests(APITestCase):
    def setUp(self):
        self.user = make_user(script_literacy="none")
        self.client.force_authenticate(self.user)
        self.session = self.client.post(START_URL).data
        self.id = self.session["id"]

    def submit(self, step, answers, **extra):
        response = self.client.post(
            answer_url(self.id),
            {"step": step, "answers": answers, **extra},
            format="json",
        )
        if response.status_code == 200:
            self.session = response.data["session"]
        return response

    def answer(self, value):
        return self.submit(self.session["step"], [value])

    def begin(self, topics=("Подорожі",), words="gamarjoba"):
        self.submit(1, ["\n".join(topics)], topics=list(topics))
        return self.submit(2, [words])

    def test_none_uses_only_reading_with_transliteration_and_ai_sets_level(self):
        self.begin()
        assert self.session["step"] == 3
        assert self.session["prompt"]["direction"] == "translate_to_native"
        assert self.session["prompt"]["difficulty"] == "A0"
        assert self.session["phrases"][0]["transliteration"]
        assert "translation" not in self.session["phrases"][0]

        assert self.answer("yak spravy").status_code == 200
        assert self.session["prompt"]["direction"] == "translate_to_native"
        assert self.answer("Я живу в Тбілісі й працюю в кафе.").status_code == 200
        assert self.session["prompt"]["direction"] == "translate_to_native"
        assert self.answer("Поїзд відправляється о шостій, тому нам треба прийти на вокзал раніше.").status_code == 200
        assert self.session["prompt"]["direction"] == "translate_to_native"
        assert self.answer("Учора мені не вдалося піти до магазину, тому сьогодні я куплю хліб.").status_code == 200
        assert self.session["prompt"]["direction"] == "translate_to_native"
        response = self.answer("Якщо завтра буде гарна погода, зустрінемося біля парку після роботи.")

        assert response.status_code == 200, response.data
        assert self.session["status"] == "completed"
        assert self.session["result"]["cefr_level"] == "A2.0"
        self.user.refresh_from_db()
        assert self.user.is_calibrated is True
        assert self.user.cefr_level == "A2.0"

    def test_none_ai_level_and_normalized_words_come_from_the_ai(self):
        self.begin(topics=["Подорожі"], words="gamarjoba")
        with patch("tutor.services.calibration.ai_calibration.evaluate", return_value=({
            "cefr_level": "A1.0",
            "known_words": [
                {"original": "gamarjoba", "word_target": "გამარჯობა", "word_native": "привіт"},
            ],
            "starting_focus": "Базові вітання",
            "recommended_topic": "Знайомство",
            "placement_notes": "",
        }, "test")) as evaluate:
            for _ in range(5):
                response = self.answer("")

        assert response.status_code == 200, response.data
        result = self.session["result"]
        assert result["cefr_level"] == "A1.0"
        assert result["known_words"][0]["word_target"] == "გამარჯობა"
        assert result["known_words"][0]["word_native"] == "привіт"

        kwargs = evaluate.call_args.kwargs
        assert kwargs["placement"] is None
        assert kwargs["v3"] is True
        assert kwargs["script_literacy"] == "none"
        assert kwargs["topics"] == ["Подорожі"]
        assert kwargs["known_words"] == ["gamarjoba"]
        assert len(kwargs["transcript"]) == 5

    def test_none_ai_failure_keeps_session_in_progress(self):
        self.begin(topics=[], words="")
        with self.settings(AI_MOCK=False, AI_ENABLED=True):
            with patch("tutor.services.calibration.ai_calibration.evaluate", side_effect=AIError("down")):
                for _ in range(4):
                    assert self.answer("").status_code == 200
                failed = self.answer("")

        assert failed.status_code == 502
        assert failed.data["code"] == "ai_failed"
        session = CalibrationSession.objects.get(pk=self.id)
        assert session.status == CalibrationSession.Status.IN_PROGRESS
        assert session.step == 7
        self.user.refresh_from_db()
        assert self.user.is_calibrated is False

    def test_none_invalid_ai_level_does_not_invent_a_local_level(self):
        self.begin(topics=[], words="")
        with patch("tutor.services.calibration.ai_calibration.evaluate", return_value=({
            "cefr_level": "C1.0",
            "known_words": [],
            "starting_focus": "",
            "recommended_topic": "",
            "placement_notes": "",
        }, "test")):
            for _ in range(4):
                assert self.answer("").status_code == 200
            failed = self.answer("")

        assert failed.status_code == 502
        assert failed.data["code"] == "ai_failed"
        session = CalibrationSession.objects.get(pk=self.id)
        assert session.status == CalibrationSession.Status.IN_PROGRESS
        assert session.step == 7
        self.user.refresh_from_db()
        assert self.user.is_calibrated is False


class VocabularyModelTests(APITestCase):
    def test_normalize_word(self):
        assert normalize_word("  Привіт!!! ") == "привіт"
        assert normalize_word("გამარჯობა,") == "გამარჯობა"
        assert normalize_word("добрий   день") == "добрий день"

    def test_word_key_is_computed_on_save(self):
        user = make_user()
        word = Vocabulary.objects.create(user=user, word_target="  Дякую! ")

        assert word.word_key == "дякую"
