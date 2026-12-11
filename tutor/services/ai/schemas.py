"""Pydantic-схеми структурованих відповідей Gemini."""

from pydantic import BaseModel, ConfigDict, Field


class Phrase(BaseModel):
    text: str
    translation: str = ""
    transliteration: str = ""


class PhraseSet(BaseModel):
    phrases: list[Phrase] = Field(default_factory=list)


class KnownWord(BaseModel):
    # У cal-v3 учень міг написати слово латиницею чи кирилицею —
    # `original` повертає саме його запис, а `word_target` — оригінальне письмо.
    original: str = Field(default="", max_length=200)
    word_target: str = Field(max_length=200)
    word_native: str = Field(default="", max_length=200)
    transliteration: str = Field(default="", max_length=200)


class CalibrationResult(BaseModel):
    cefr_level: str
    known_words: list[KnownWord] = Field(default_factory=list)
    starting_focus: str = ""
    recommended_topic: str = ""
    placement_notes: str = ""


# --- Урок --------------------------------------------------------------------


class LessonContent(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class SharedChatTurn(LessonContent):
    uk: str
    ka: str
    uk_transliteration: str
    ka_transliteration: str


class SharedTheme(LessonContent):
    """Спільна тема пари: обидві мови + нейтральний контекст місії."""

    topic_uk: str = Field(max_length=200)
    topic_ka: str = Field(max_length=200)
    mission_context: str
    dialogue_steps: list[str]
    chat_dialogue: list[SharedChatTurn]
    used_request: int = 0
    declined_requests: list[int] = Field(default_factory=list)


class GrammarExample(LessonContent):
    target: str
    native: str
    transliteration: str
    note: str


class LessonGrammar(LessonContent):
    title: str
    explanation: str
    examples: list[GrammarExample]
    ideas: list[str]
    common_mistakes: list[str]


class LessonWord(LessonContent):
    target: str
    native: str
    transliteration: str
    example_target: str
    example_native: str
    example_transliteration: str


class LessonDrill(LessonContent):
    id: str
    type: str
    prompt: str
    hint: str
    accepted_answers: list[str]
    accepted_transliterations: list[str]
    explanation: str
    vocab_refs: list[str]
    transliteration: str


class LiveMission(LessonContent):
    text_target: str
    text_native: str
    scenario: str
    hint: str


class PersonalChatTurn(LessonContent):
    target: str
    native: str
    transliteration: str
    vocab_ref: str


class UserLesson(LessonContent):
    topic_target: str = Field(max_length=200)
    topic_native: str = Field(max_length=200)
    goal: str
    grammar: LessonGrammar
    vocabulary: list[LessonWord]
    drills: list[LessonDrill]
    chat_turns: list[PersonalChatTurn]
    live_mission: LiveMission
    estimated_minutes: int
    cefr_level: str


class DrillVerdict(BaseModel):
    is_correct: bool
    feedback: str = ""
    corrected_version: str = ""
