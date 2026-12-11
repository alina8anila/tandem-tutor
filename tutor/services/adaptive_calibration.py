"""Pick and assess individual reading and writing probes."""

from tutor.services import checks
from tutor.services.ai import checks as ai_checks
from tutor.services.ai.phrases import adaptive_phrase
from tutor.services.languages import teaching_language

BANDS = ("A0", "A1", "A2")

# cal-v3: теми (1), слова (2) і п'ять адаптивних завдань (3–7).
TOTAL_STEPS = 7
PROBE_START = 3

# Старіші адаптивні сесії: слова (1) і п'ять завдань (2–6).
LEGACY_TOTAL_STEPS = 6
LEGACY_PROBE_START = 2


def next_question(questions, step, last_correct, user, *, probe_index=0):
    band = questions[-1]["band"] if questions else 0
    if last_correct is not None:
        band = max(0, min(len(BANDS) - 1, band + (1 if last_correct else -1)))

    # Без абетки калібрування лише на читання й переклад рідною мовою.
    if user.script_literacy == "none":
        direction = "translate_to_native"
    else:
        same_band = [question for question in questions if question["band"] == band]
        if same_band:
            last_direction = same_band[-1]["direction"]
            direction = (
                "translate_to_target"
                if last_direction == "translate_to_native"
                else "translate_to_native"
            )
        else:
            direction = "translate_to_native" if probe_index % 2 == 0 else "translate_to_target"

    same_band = [question for question in questions if question["band"] == band]
    index = len(same_band)
    question = adaptive_phrase(user.target_lang, band, index, direction)
    return {**question, "step": step, "band": band, "direction": direction}


def grade(user, question, answer):
    if not answer:
        return None
    drill = {
        "type": question["direction"],
        "prompt": question["text"],
        "accepted_answers": [question["translation"]],
        "accepted_transliterations": [question["answer_transliteration"]],
    }
    language = checks.expected_language(user, drill)
    normalized = checks.normalize_answer(answer, language)
    if normalized == checks.normalize_answer(question["translation"], language):
        return True
    if language in {"uk", "ka"} and any(checks.is_romanized(char) for char in normalized):
        return checks.is_romanized(normalized) and bool(
            checks.local_match(drill, normalized, language, fuzzy_transliteration=True)
        )
    if not normalized:
        return False
    if not checks.allow_ai(user):
        raise checks.CheckError(
            "Забагато перевірок за хвилину. Спробуй ще раз за мить.",
            status=429, code="check_throttled",
        )

    verdict, _ = ai_checks.evaluate_drill(
        drill=drill,
        answer=answer,
        target_lang=user.target_lang,
        native_lang=user.native_lang,
        explanation_lang=teaching_language(user.native_lang),
        placement_probe=True,
    )
    return verdict["is_correct"]


def placement_level(transcript):
    successful = [probe for probe in transcript if probe["correct"] is True]
    both_directions = {"translate_to_native", "translate_to_target"}
    for band in (2, 1):
        evidence = [probe for probe in successful if probe["band"] >= band]
        directions = {probe["direction"] for probe in evidence}
        if directions == both_directions:
            return f"{BANDS[band]}.0"
    if (
        sum(probe["band"] >= 1 for probe in successful) >= 2
        and {probe["direction"] for probe in successful} == both_directions
    ):
        return "A1.0"
    return "A0.5" if successful else "A0.0"
