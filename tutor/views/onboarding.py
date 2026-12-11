from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.serializers import UserSerializer
from tutor.serializers import CalibrationAnswerSerializer, SurveySerializer
from tutor.services import calibration as calibration_service
from tutor.services.ai.client import AIError
from tutor.services.checks import CheckError
from tutor.services.calibration import CalibrationError


def _error(exc: CalibrationError) -> Response:
    return Response({"detail": exc.detail, "code": exc.code}, status=exc.status)


class SurveyView(APIView):
    def post(self, request):
        serializer = SurveySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = request.user
        fields = ["script_literacy"]
        user.script_literacy = serializer.validated_data["script_literacy"]

        explanation_lang = serializer.validated_data.get("explanation_lang")
        if explanation_lang:
            user.explanation_lang = explanation_lang
            fields.append("explanation_lang")

        if user.survey_completed_at is None:
            user.survey_completed_at = timezone.now()
            fields.append("survey_completed_at")

        user.save(update_fields=fields)
        return Response(UserSerializer(user).data)


class CalibrationStartView(APIView):
    def post(self, request):
        try:
            session, created = calibration_service.start_session(request.user)
        except CalibrationError as exc:
            return _error(exc)
        payload = calibration_service.session_payload(session)
        return Response(
            payload,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class CalibrationDetailView(APIView):
    def get(self, request, session_id):
        try:
            session = calibration_service.get_session(request.user, session_id)
        except CalibrationError as exc:
            return _error(exc)
        return Response(calibration_service.session_payload(session))


class CalibrationAnswerView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ai"

    def post(self, request, session_id):
        serializer = CalibrationAnswerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            session = calibration_service.get_session(request.user, session_id)
            session = calibration_service.submit_answers(
                session, serializer.validated_data.get("answers"),
                expected_step=serializer.validated_data.get("step"),
                topics=serializer.validated_data.get("topics"),
                revise=serializer.validated_data["revise"],
                revision=serializer.validated_data.get("revision"),
            )
        except CalibrationError as exc:
            return _error(exc)
        except CheckError as exc:
            return Response({"detail": exc.detail, "code": exc.code}, status=exc.status)
        except AIError:
            return Response(
                {
                    "detail": "Не вдалося перевірити відповідь. Спробуй ще раз.",
                    "code": "ai_failed",
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            {
                "session": calibration_service.session_payload(session),
                "user": UserSerializer(session.user).data,
            }
        )


class CalibrationRestartView(APIView):
    def post(self, request, session_id):
        try:
            session = calibration_service.get_session(request.user, session_id)
            session = calibration_service.restart_session(session)
        except CalibrationError as exc:
            return _error(exc)
        return Response(calibration_service.session_payload(session))
