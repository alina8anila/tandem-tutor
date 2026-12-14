from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from tutor.models import Vocabulary, VocabularyReview, normalize_word
from tutor.services import vocabulary


class WordSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vocabulary
        fields = (
            "id", "word_target", "word_native", "transliteration", "status", "source",
            "interval_days", "next_review_at",
        )
        read_only_fields = ("id", "source", "interval_days", "next_review_at")

    def validate_word_target(self, value):
        if not normalize_word(value):
            raise serializers.ValidationError("Введи слово або фразу.")
        return value


class RatingSerializer(serializers.Serializer):
    result = serializers.ChoiceField(choices=VocabularyReview.Result.values)
    review_id = serializers.UUIDField(default=uuid4)


class VocabularyView(APIView):
    def get(self, request):
        words = Vocabulary.objects.filter(user=request.user)
        if request.query_params.get("due") == "1":
            words = vocabulary.due_words(request.user)
        state = request.query_params.get("status")
        if state:
            words = words.filter(status=state)
        query = request.query_params.get("q", "").strip()[:200]
        if query:
            words = words.filter(
                Q(word_key__contains=normalize_word(query)) | Q(word_native__icontains=query)
                | Q(transliteration__icontains=query)
            )
        paginator = PageNumberPagination()
        paginator.page_size = 20
        page = paginator.paginate_queryset(words, request)
        return paginator.get_paginated_response(WordSerializer(page, many=True).data)

    @transaction.atomic
    def post(self, request):
        many = isinstance(request.data, list)
        options = {"allow_empty": False, "max_length": 50} if many else {}
        serializer = WordSerializer(data=request.data, many=many, **options)
        serializer.is_valid(raise_exception=True)
        get_user_model().objects.select_for_update().only("pk").get(pk=request.user.pk)
        values = serializer.validated_data if many else [serializer.validated_data]
        words = [
            Vocabulary.objects.get_or_create(
                user=request.user, word_key=normalize_word(item["word_target"]),
                defaults={**item, "source": Vocabulary.Source.MANUAL},
            )[0]
            for item in values
        ]
        return Response(WordSerializer(words if many else words[0], many=many).data, status=status.HTTP_201_CREATED)


class VocabularyDetailView(APIView):
    @transaction.atomic
    def patch(self, request, word_id):
        word = get_object_or_404(Vocabulary.objects.select_for_update(), user=request.user, pk=word_id)
        allowed = ("word_native", "transliteration", "status")
        serializer = WordSerializer(word, data={key: request.data[key] for key in allowed if key in request.data}, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data.get("status") == Vocabulary.Status.LEARNING and word.status == Vocabulary.Status.KNOWN:
            serializer.save(next_review_at=None, interval_days=0, review_state={})
        else:
            serializer.save()
        return Response(serializer.data)

    def delete(self, request, word_id):
        get_object_or_404(Vocabulary, user=request.user, pk=word_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class VocabularyDueView(APIView):
    def get(self, request):
        cards, remaining, next_learning_at, now = vocabulary.deck(request.user)
        serialized = WordSerializer(cards, many=True).data
        for word, data in zip(cards, serialized, strict=True):
            data["rating_delays"] = vocabulary.rating_delays(word, now)
        return Response({
            "count": len(cards), "remaining": remaining, "cards": serialized, "next_learning_at": next_learning_at,
        })


class VocabularyReviewView(APIView):
    def post(self, request, word_id):
        serializer = RatingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            word = vocabulary.review(request.user, word_id, **serializer.validated_data)
        except vocabulary.ReviewError as exc:
            code = status.HTTP_404_NOT_FOUND if exc.code == "vocabulary_missing" else status.HTTP_409_CONFLICT
            return Response({"code": exc.code}, status=code)
        return Response(WordSerializer(word).data)
