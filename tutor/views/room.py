from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from tutor.serializers import RoomSerializer


class RoomView(APIView):
    def get(self, request):
        room = request.user.room
        if room is None:
            return Response(
                {"detail": "Кімнату не знайдено"}, status=status.HTTP_404_NOT_FOUND
            )
        return Response(RoomSerializer(room).data)


class RotateInviteView(APIView):
    def post(self, request):
        room = request.user.room
        if room is None:
            return Response(
                {"detail": "Кімнату не знайдено"}, status=status.HTTP_404_NOT_FOUND
            )
        if room.is_full:
            return Response(
                {"detail": "Кімната вже повна"}, status=status.HTTP_400_BAD_REQUEST
            )
        room.rotate_invite()
        return Response(RoomSerializer(room).data)
