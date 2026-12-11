from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from tutor.models import INVITE_ALPHABET, INVITE_LENGTH, Room


class HealthTests(TestCase):
    def test_health_reports_ok_and_db(self):
        response = self.client.get(reverse("tutor:health"))

        assert response.status_code == 200
        assert response.json() == {"status": "ok", "db": "ok", "ai_mode": "mock"}

    def test_health_reports_real_ai_mode(self):
        with self.settings(AI_MOCK=False, AI_ENABLED=True):
            response = self.client.get(reverse("tutor:health"))

        assert response.status_code == 200
        assert response.json()["ai_mode"] == "real"


class SpaShellTests(TestCase):
    def test_index_is_served_at_root(self):
        response = self.client.get("/")

        assert response.status_code == 200
        assert b"Tandem Tutor" in response.content
        assert b"/manifest.webmanifest" in response.content
        assert b'<script type="importmap">' in response.content
        assert b'"/static/js/screens/calibration.js":' in response.content

    def test_deep_link_falls_back_to_index(self):
        response = self.client.get("/lesson/123")

        assert response.status_code == 200
        assert b"Tandem Tutor" in response.content

    def test_manifest_is_served_from_root(self):
        response = self.client.get("/manifest.webmanifest")

        assert response.status_code == 200
        assert "manifest" in response["Content-Type"]
        body = b"".join(response.streaming_content)
        assert b'"display": "standalone"' in body

    def test_service_worker_is_served_from_root(self):
        response = self.client.get("/sw.js")

        assert response.status_code == 200
        assert "javascript" in response["Content-Type"]
        assert response["Cache-Control"] == "no-cache"

    def test_offline_page_is_served(self):
        response = self.client.get("/offline.html")

        assert response.status_code == 200
        assert "text/html" in response["Content-Type"]

    def test_unknown_api_route_is_not_spa(self):
        response = self.client.get("/api/v1/does-not-exist/")

        assert response.status_code == 404


class RoomTests(TestCase):
    def test_invite_code_is_generated(self):
        room = Room.objects.create(lang_a="uk", lang_b="ka")

        assert len(room.invite_code) == INVITE_LENGTH
        assert set(room.invite_code) <= set(INVITE_ALPHABET)

    def test_invite_code_is_unique_attempt(self):
        first = Room.objects.create(lang_a="uk", lang_b="ka")
        second = Room.objects.create(lang_a="uk", lang_b="ka")

        assert first.invite_code != second.invite_code

    def test_room_is_full_with_two_members(self):
        room = Room.objects.create(lang_a="uk", lang_b="ka")
        assert room.is_full is False

        User.objects.create_user(username="a", password="x", room=room)
        assert room.is_full is False

        User.objects.create_user(username="b", password="x", room=room)
        assert room.is_full is True
