from django.contrib.auth.hashers import check_password
from django.db import transaction
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from accounts.models import User
from tutor.models import Lesson, Room


class IncorrectPassword(Exception):
    pass


@transaction.atomic
def delete_account(user, password):
    # Match the room-first lock order used by invites and lesson completion.
    room = Room.objects.select_for_update().filter(pk=user.room_id).first() if user.room_id else None
    account = User.objects.select_for_update(no_key=True).get(pk=user.pk)
    if not check_password(password, account.password):
        raise IncorrectPassword

    user_key = str(account.pk)
    if room:
        room.lessons.filter(solo_user__isnull=True, status__in=Lesson.ACTIVE_STATUSES).update(
            status=Lesson.Status.ABANDONED,
        )
        for lesson in room.lessons.filter(shared_json__level_after__has_key=user_key):
            del lesson.shared_json["level_after"][user_key]
            lesson.save(update_fields=["shared_json"])

    tokens = OutstandingToken.objects.filter(user=account)
    BlacklistedToken.objects.bulk_create(
        [
            BlacklistedToken(token_id=token_id)
            for token_id in tokens.filter(expires_at__gt=timezone.now()).values_list("pk", flat=True)
        ],
        ignore_conflicts=True,
    )
    tokens.update(token="")
    account.delete()

    if room:
        partner = room.members.first()
        if partner is None:
            room.delete()
        else:
            if partner.target_lang == room.lang_b:
                room.lang_a, room.lang_b = room.lang_b, room.lang_a
                room.save(update_fields=["lang_a", "lang_b"])
            room.rotate_invite()
