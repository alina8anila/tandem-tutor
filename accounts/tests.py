from django.contrib.auth import get_user_model
from django.test import TestCase

from tutor.models import Room

User = get_user_model()


class CustomUserTests(TestCase):
    def test_native_lang_is_derived_from_target(self):
        learns_georgian = User.objects.create_user(
            username="alina", password="x", target_lang="ka"
        )
        learns_ukrainian = User.objects.create_user(
            username="giorgi", password="x", target_lang="uk"
        )

        assert learns_georgian.native_lang == "uk"
        assert learns_ukrainian.native_lang == "ka"

    def test_native_lang_stays_blank_without_target(self):
        user = User.objects.create_user(username="nobody", password="x")

        assert user.native_lang == ""

    def test_partner_returns_other_room_member(self):
        room = Room.objects.create(lang_a="uk", lang_b="ka")
        alina = User.objects.create_user(username="alina", password="x", room=room)
        giorgi = User.objects.create_user(username="giorgi", password="x", room=room)

        assert alina.partner == giorgi
        assert giorgi.partner == alina

    def test_partner_is_none_without_room(self):
        user = User.objects.create_user(username="solo", password="x")

        assert user.partner is None

    def test_username_is_used_in_str_when_no_display_name(self):
        user = User.objects.create_user(username="alina", password="x")

        assert str(user) == "alina"

    def test_display_name_is_used_in_str(self):
        user = User.objects.create_user(
            username="alina", password="x", display_name="Аліна"
        )

        assert str(user) == "Аліна"
