from unittest.mock import patch

from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from tutor.models import CalibrationSession, Room, Vocabulary, normalize_word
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
        assert first.data["prompt"]["fields"] == 1
        assert CalibrationSession.objects.filter(user=user).count() == 1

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
                "starting_focus": "English explanation",
                "recommended_topic": "English topic",
                "placement_notes": "English placement notes",
            }, "test"),
        ) as evaluate:
            second = self.client.post(url, {"answers": ["Привіт"]}, format="json")
            assert "თარგმნე" in second.data["session"]["prompt"]["text"]
            third = self.client.post(url, {"answers": ["", ""]}, format="json")
            assert third.data["session"]["source"]["text"] == "მე სახლში მივდივარ."
            done = self.client.post(url, {"answers": [""]}, format="json")

        assert done.status_code == 200, done.data
        result = done.data["session"]["result"]
        assert evaluate.call_args.kwargs["explanation_lang"] == "ka"
        assert "ანბანი" in result["starting_focus"]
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


class CalibrationFlowTests(APITestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_authenticate(self.user)
        self.session_id = self.client.post(START_URL).data["id"]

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


class VocabularyModelTests(APITestCase):
    def test_normalize_word(self):
        assert normalize_word("  Привіт!!! ") == "привіт"
        assert normalize_word("გამარჯობა,") == "გამარჯობა"
        assert normalize_word("добрий   день") == "добрий день"

    def test_word_key_is_computed_on_save(self):
        user = make_user()
        word = Vocabulary.objects.create(user=user, word_target="  Дякую! ")

        assert word.word_key == "дякую"
