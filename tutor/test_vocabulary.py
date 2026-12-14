from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.utils import timezone
from fsrs import State
from rest_framework.test import APITestCase

from tutor.models import Vocabulary, VocabularyReview
from tutor.services.vocabulary import SCHEDULER
from tutor.test_lessons import make_user

URL = "/api/v1/vocabulary/"


class VocabularyTests(APITestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_authenticate(self.user)

    def add_word(self, text, **extra):
        return Vocabulary.objects.create(user=self.user, word_target=text, **extra)

    def rate(self, word, result, review_id=None):
        payload = {"result": result}
        if review_id:
            payload["review_id"] = str(review_id)
        return self.client.post(f"{URL}{word.pk}/review/", payload, format="json")

    def test_list_and_manual_add_are_private_and_deduplicated(self):
        peer = make_user("peer")
        Vocabulary.objects.create(user=peer, word_target="წყალი")
        response = self.client.post(URL, [
            {"word_target": "ყავა", "word_native": "кава"},
            {"word_target": " ყავა! "},
        ], format="json")
        assert response.status_code == 201
        assert response.data[0]["id"] == response.data[1]["id"]
        assert self.client.get(URL, {"q": "кава"}).data["count"] == 1
        assert self.client.get(URL, {"q": "წყალი"}).data["count"] == 0
        existing = Vocabulary.objects.get(user=self.user)
        assert existing.word_native == "кава"
        other = Vocabulary.objects.get(user=peer)
        assert self.rate(other, "good").status_code == 404
        assert self.client.patch(f"{URL}{other.pk}/", {"status": "known"}).status_code == 404

    def test_ratings_schedule_cards_and_retries_do_not_count_twice(self):
        word = self.add_word("ყავა")
        retry_id = uuid4()
        now = timezone.now()
        with patch("tutor.services.vocabulary.timezone.now", return_value=now):
            deck = self.client.get(URL + "due/").data
            delays = deck["cards"][0]["rating_delays"]
            assert delays["again"] == 60
            assert delays["again"] < delays["hard"] < delays["good"] < delays["easy"]
            again = self.rate(word, "again", retry_id)
            assert again.status_code == 200 and again.data["interval_days"] == 0
            assert self.rate(word, "again", retry_id).status_code == 200
            assert VocabularyReview.objects.filter(word=word).count() == 1
            [card] = self.client.get(URL + "due/").data["cards"]
            assert card["id"] == word.pk
            assert card["next_review_at"] == again.data["next_review_at"]
            assert self.rate(word, "hard").status_code == 200
            word.refresh_from_db()
            assert word.next_review_at == now + timedelta(seconds=card["rating_delays"]["hard"])
            assert word.review_state["state"] == State.Learning
            assert word.times_practiced == 2 and word.times_correct == 1
        with patch("tutor.services.vocabulary.timezone.now", return_value=word.next_review_at):
            assert self.rate(word, "easy").status_code == 200
            word.refresh_from_db()
            assert word.interval_days > 0
            assert word.review_state["state"] == State.Review
        with patch("tutor.services.vocabulary.timezone.now", return_value=word.next_review_at):
            assert self.rate(word, "again").status_code == 200
            word.refresh_from_db()
            assert word.interval_days == 0
            assert word.review_state["state"] == State.Relearning

    def test_legacy_card_keeps_due_date_and_enters_fsrs_review(self):
        due = timezone.now() + timedelta(days=3)
        word = self.add_word("წყალი", interval_days=7, next_review_at=due)
        assert self.client.get(URL + "due/").data["count"] == 0
        with patch("tutor.services.vocabulary.timezone.now", return_value=due):
            response = self.rate(word, "good")
            assert response.status_code == 200
        word.refresh_from_db()
        assert word.review_state["state"] == State.Review
        assert word.interval_days > 7

    def test_deck_limits_distinct_cards_but_allows_early_learning_steps(self):
        self.add_word("ფანჯარა", status=Vocabulary.Status.KNOWN)
        words = [self.add_word(f"სიტყვა {index}") for index in range(21)]
        deck = self.client.get(URL + "due/").data
        assert deck["count"] == 20
        assert deck["remaining"] == 20
        now = timezone.now().replace(hour=12, minute=0)
        with patch("tutor.services.vocabulary.timezone.now", return_value=now):
            for word in words[:19]:
                assert self.rate(word, "easy").status_code == 200
            assert self.rate(words[19], "again").status_code == 200
            assert self.rate(words[20], "good").data["code"] == "vocabulary_daily_limit"
            deck = self.client.get(URL + "due/").data
            assert deck["remaining"] == 0
            assert [card["id"] for card in deck["cards"]] == [words[19].pk]
            assert self.rate(words[19], "hard").status_code == 200

    def test_learning_ahead_waits_for_ready_cards_and_respects_twenty_minutes(self):
        learning = self.add_word("ყავა")
        ready = self.add_word("წყალი")
        scheduled = self.add_word("ჩაი", interval_days=7, next_review_at=timezone.now() + timedelta(minutes=2))
        now = timezone.now()
        with patch.object(SCHEDULER, "learning_steps", (timedelta(minutes=21),)):
            with patch("tutor.services.vocabulary.timezone.now", return_value=now):
                assert self.rate(learning, "again").status_code == 200
                assert [card["id"] for card in self.client.get(URL + "due/").data["cards"]] == [ready.pk]
                assert self.rate(ready, "easy").status_code == 200
                deck = self.client.get(URL + "due/").data
                assert deck["cards"] == []
                assert deck["next_learning_at"] == now + timedelta(minutes=1)
                assert self.rate(learning, "easy").data["code"] == "vocabulary_not_due"
                assert self.rate(scheduled, "good").data["code"] == "vocabulary_not_due"
            with patch("tutor.services.vocabulary.timezone.now", return_value=now + timedelta(minutes=1)):
                assert [card["id"] for card in self.client.get(URL + "due/").data["cards"]] == [learning.pk]
                assert self.rate(learning, "easy").status_code == 200

    def test_known_word_can_be_added_to_daily_deck(self):
        word = self.add_word("წყალი", status=Vocabulary.Status.KNOWN, next_review_at=timezone.now() + timedelta(days=4))
        assert self.client.get(URL + "due/").data["count"] == 0
        assert self.client.patch(f"{URL}{word.pk}/", {"status": "learning", "word_native": "вода"}).status_code == 200
        deck = self.client.get(URL + "due/").data
        assert deck["count"] == 1
        assert deck["cards"][0]["word_native"] == "вода"
