from rest_framework import serializers, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from tutor.services import lessons as lesson_service
from tutor.services.ai.client import AIError
from tutor.services.checks import CheckError
from tutor.services.lessons import LessonError


class LegacyLessonModeSerializer(serializers.Serializer):
    solo = serializers.BooleanField(required=False)

    def validate_solo(self, value):
        if value:
            raise serializers.ValidationError("Зараз доступні лише парні уроки.", code="paired_only")
        return value


class PracticeRoundSerializer(serializers.Serializer):
    practice_round = serializers.IntegerField(min_value=1, default=1)


class DrillAnswerSerializer(PracticeRoundSerializer):
    answer = serializers.CharField(max_length=500, trim_whitespace=True)


def _error(exc) -> Response:
    return Response(
        {"detail": exc.detail, "code": getattr(exc, "code", "lesson_error")},
        status=exc.status,
    )


class LessonGenerateView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ai"

    def post(self, request):
        mode = LegacyLessonModeSerializer(data=request.data)
        mode.is_valid(raise_exception=True)
        try:
            lesson, created = lesson_service.generate(request.user)
        except LessonError as exc:
            return _error(exc)
        payload = lesson_service.lesson_payload(lesson, request.user)
        return Response(
            payload,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class LessonCurrentView(APIView):
    def get(self, request):
        mode = LegacyLessonModeSerializer(data=request.query_params.dict())
        mode.is_valid(raise_exception=True)
        lesson = lesson_service.current_for(request.user)
        if lesson is None:
            return Response({"lesson": None})
        return Response({"lesson": lesson_service.lesson_payload(lesson, request.user)})


class LessonDetailView(APIView):
    def get(self, request, lesson_id):
        try:
            lesson = lesson_service.get_lesson(request.user, lesson_id)
        except LessonError as exc:
            return _error(exc)
        return Response({"lesson": lesson_service.lesson_payload(lesson, request.user)})


class LessonHistoryView(APIView):
    def get(self, request):
        paginator = PageNumberPagination()
        paginator.page_size = 10
        page = paginator.paginate_queryset(lesson_service.lesson_history(request.user), request)
        return paginator.get_paginated_response([lesson_service.history_item(item, request.user) for item in page])


class LessonReadyView(APIView):
    def post(self, request, lesson_id):
        try:
            lesson = lesson_service.mark_ready(request.user, lesson_id)
        except LessonError as exc:
            return _error(exc)
        data = lesson_service.lesson_payload(lesson, request.user)
        return Response({
            "lesson": data,
            **{field: data[field] for field in ("me_ready", "partner_ready", "mission_unlocked", "theme_chooser")},
        })


class LessonMissionConfirmView(APIView):
    def post(self, request, lesson_id):
        try:
            lesson = lesson_service.confirm_mission(request.user, lesson_id)
        except LessonError as exc:
            return _error(exc)
        return Response({"lesson": lesson_service.lesson_payload(lesson, request.user)})


class LessonReplayView(APIView):
    def post(self, request, lesson_id):
        serializer = PracticeRoundSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            lesson = lesson_service.restart_practice(
                request.user, lesson_id, serializer.validated_data["practice_round"],
            )
        except LessonError as exc:
            return _error(exc)
        return Response({"lesson": lesson_service.lesson_payload(lesson, request.user)})


class DrillAnswerView(APIView):
    def post(self, request, lesson_id, drill_id):
        serializer = DrillAnswerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            result = lesson_service.answer_drill(
                request.user,
                lesson_id,
                drill_id,
                **serializer.validated_data,
            )
        except LessonError as exc:
            return _error(exc)
        except CheckError as exc:
            return _error(exc)
        except AIError:
            return Response(
                {
                    "detail": "Не вдалося перевірити відповідь. Спробуй ще раз.",
                    "code": "ai_failed",
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(result)
