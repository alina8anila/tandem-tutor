from rest_framework.test import APITestCase

from accounts.models import User

PASSWORD = "Str0ngPass!123"
REGISTER_URL = "/api/v1/auth/register/"
ROOM_URL = "/api/v1/room/"
ROTATE_URL = "/api/v1/room/rotate-invite/"


def register(client, username="alina", target_lang="ka", invite_code=""):
    return client.post(
        REGISTER_URL,
        {
            "username": username,
            "password": PASSWORD,
            "display_name": username.title(),
            "target_lang": target_lang,
            "invite_code": invite_code,
        },
        format="json",
    )


def auth_header(response):
    return {"HTTP_AUTHORIZATION": f"Bearer {response.data['access']}"}


class RoomApiTests(APITestCase):
    def setUp(self):
        self.registration = register(self.client)
        self.auth = auth_header(self.registration)
        self.invite = self.registration.data["user"]["room"]["invite_code"]

    def test_room_requires_auth(self):
        assert self.client.get(ROOM_URL).status_code == 401

    def test_room_returns_members_and_invite(self):
        response = self.client.get(ROOM_URL, **self.auth)

        assert response.status_code == 200
        assert response.data["invite_code"] == self.invite
        assert response.data["is_full"] is False
        assert [m["username"] for m in response.data["members"]] == ["alina"]

    def test_rotate_invite_changes_code(self):
        response = self.client.post(ROTATE_URL, **self.auth)

        assert response.status_code == 200
        assert response.data["invite_code"] != self.invite

        old_code = register(self.client, username="old", invite_code=self.invite)
        assert old_code.status_code == 400

        new_code = register(
            self.client, username="giorgi", invite_code=response.data["invite_code"]
        )
        assert new_code.status_code == 201

    def test_rotate_invite_blocked_when_room_is_full(self):
        register(self.client, username="giorgi", invite_code=self.invite)

        response = self.client.post(ROTATE_URL, **self.auth)

        assert response.status_code == 400
        assert User.objects.get(username="alina").room.members.count() == 2

    def test_partner_sees_same_invite(self):
        register(self.client, username="giorgi", invite_code=self.invite)
        login = self.client.post(
            "/api/v1/auth/login/",
            {"username": "giorgi", "password": PASSWORD},
            format="json",
        )

        response = self.client.get(
            ROOM_URL, HTTP_AUTHORIZATION=f"Bearer {login.data['access']}"
        )

        assert response.status_code == 200
        assert response.data["invite_code"] == self.invite
        assert response.data["is_full"] is True
