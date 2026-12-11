from rest_framework.test import APITestCase

from accounts.models import User
from tutor.models import Room

PASSWORD = "Str0ngPass!123"
REGISTER_URL = "/api/v1/auth/register/"
LOGIN_URL = "/api/v1/auth/login/"
REFRESH_URL = "/api/v1/auth/refresh/"
LOGOUT_URL = "/api/v1/auth/logout/"
ME_URL = "/api/v1/me/"


def register_payload(**overrides):
    data = {
        "username": "alina",
        "password": PASSWORD,
        "display_name": "Аліна",
        "target_lang": "ka",
        "invite_code": "",
    }
    data.update(overrides)
    return data


def register(client, **overrides):
    return client.post(REGISTER_URL, register_payload(**overrides), format="json")


class RegistrationTests(APITestCase):
    def test_first_user_creates_room(self):
        response = register(self.client)

        assert response.status_code == 201, response.data
        assert response.data["access"]
        assert response.data["refresh"]

        user = User.objects.get()
        assert user.target_lang == "ka"
        assert user.native_lang == "uk"
        assert user.explanation_lang == "uk"
        assert user.room is not None

        room = Room.objects.get()
        assert (room.lang_a, room.lang_b) == ("ka", "uk")
        assert response.data["user"]["room"]["invite_code"] == room.invite_code
        assert response.data["user"]["next_screen"] == "survey"

    def test_invited_user_joins_and_ignores_client_target_lang(self):
        first = register(self.client)
        invite = first.data["user"]["room"]["invite_code"]

        response = register(
            self.client,
            username="giorgi",
            display_name="Гіоргі",
            target_lang="ka",  # клієнт намагається нав'язати мову
            invite_code=invite,
        )

        assert response.status_code == 201, response.data
        user = User.objects.get(username="giorgi")
        assert user.target_lang == "uk"  # мову визначив сервер
        assert user.native_lang == "ka"
        assert user.explanation_lang == "ka"
        assert user.room == User.objects.get(username="alina").room
        assert user.room.members.count() == 2

    def test_third_user_is_rejected(self):
        invite = register(self.client).data["user"]["room"]["invite_code"]
        register(self.client, username="giorgi", invite_code=invite)

        response = register(self.client, username="third", invite_code=invite)

        assert response.status_code == 400
        assert "invite_code" in response.data

    def test_registration_without_invite_creates_a_second_room(self):
        first = register(self.client)

        response = register(self.client, username="giorgi", target_lang="uk")

        assert response.status_code == 201, response.data
        initial_room = User.objects.get(username="alina").room
        new_room = User.objects.get(username="giorgi").room
        assert Room.objects.count() == 2
        assert initial_room.members.count() == new_room.members.count() == 1
        assert (new_room.lang_a, new_room.lang_b) == ("uk", "ka")
        invite = response.data["user"]["room"]["invite_code"]
        assert invite != first.data["user"]["room"]["invite_code"]

        partner = register(self.client, username="partner", invite_code=invite)

        assert partner.status_code == 201, partner.data
        assert User.objects.get(username="partner").room == new_room
        assert initial_room.members.count() == 1
        assert new_room.members.count() == 2

    def test_invalid_invite_code(self):
        register(self.client)

        response = register(self.client, username="giorgi", invite_code="WRONG123")

        assert response.status_code == 400
        assert "invite_code" in response.data

    def test_target_lang_is_required_for_first_user(self):
        payload = register_payload()
        payload.pop("target_lang")

        response = self.client.post(REGISTER_URL, payload, format="json")

        assert response.status_code == 400
        assert "target_lang" in response.data

    def test_weak_password_is_rejected(self):
        response = register(self.client, password="123")

        assert response.status_code == 400
        assert "password" in response.data

    def test_duplicate_username_is_case_insensitive(self):
        register(self.client)

        response = register(self.client, username="ALINA", invite_code="WHATEVER")

        assert response.status_code == 400
        assert "username" in response.data


class AuthFlowTests(APITestCase):
    def setUp(self):
        self.registration = register(self.client)

    def test_login_me_refresh_logout(self):
        login = self.client.post(
            LOGIN_URL, {"username": "alina", "password": PASSWORD}, format="json"
        )
        assert login.status_code == 200, login.data
        access = login.data["access"]
        refresh = login.data["refresh"]
        assert login.data["user"]["username"] == "alina"

        me = self.client.get(ME_URL, HTTP_AUTHORIZATION=f"Bearer {access}")
        assert me.status_code == 200
        assert me.data["username"] == "alina"
        assert me.data["partner"] is None

        refreshed = self.client.post(REFRESH_URL, {"refresh": refresh}, format="json")
        assert refreshed.status_code == 200
        new_refresh = refreshed.data["refresh"]

        logout = self.client.post(LOGOUT_URL, {"refresh": new_refresh}, format="json")
        assert logout.status_code == 204

        reused = self.client.post(REFRESH_URL, {"refresh": new_refresh}, format="json")
        assert reused.status_code == 401

    def test_me_requires_token(self):
        response = self.client.get(ME_URL)

        assert response.status_code == 401

    def test_login_with_wrong_password(self):
        response = self.client.post(
            LOGIN_URL, {"username": "alina", "password": "nope"}, format="json"
        )

        assert response.status_code == 401

    def test_partner_appears_in_me(self):
        invite = self.registration.data["user"]["room"]["invite_code"]
        register(self.client, username="giorgi", invite_code=invite)

        login = self.client.post(
            LOGIN_URL, {"username": "giorgi", "password": PASSWORD}, format="json"
        )
        me = self.client.get(
            ME_URL, HTTP_AUTHORIZATION=f"Bearer {login.data['access']}"
        )

        assert me.status_code == 200
        assert me.data["partner"]["username"] == "alina"
        assert me.data["room"]["is_full"] is True
