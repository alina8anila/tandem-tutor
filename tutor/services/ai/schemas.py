"""Pydantic-схеми структурованих відповідей Gemini."""

from pydantic import BaseModel, Field


class Phrase(BaseModel):
    text: str
    translation: str = ""
    transliteration: str = ""


class PhraseSet(BaseModel):
    phrases: list[Phrase] = Field(default_factory=list)


class KnownWord(BaseModel):
    word_target: str = Field(max_length=200)
    word_native: str = Field(default="", max_length=200)
    transliteration: str = Field(default="", max_length=200)


class CalibrationResult(BaseModel):
    cefr_level: str
    known_words: list[KnownWord] = Field(default_factory=list)
    starting_focus: str = ""
    recommended_topic: str = ""
    placement_notes: str = ""
