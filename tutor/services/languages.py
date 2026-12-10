"""Language policy for explanations and script checks on generated content."""

import re
import unicodedata

SCRIPTS = {"uk": "CYRILLIC", "ka": "GEORGIAN", "en": "LATIN"}
QUOTED_TEXT = re.compile(r'«[^»]*»|“[^”]*”|"[^"]*"')


def teaching_language(native_lang):
    return native_lang if native_lang in SCRIPTS else "en"


def uses_teaching_script(text, language):
    script = SCRIPTS[language]
    letters = [char for char in QUOTED_TEXT.sub("", text) if char.isalpha()]
    return bool(letters) and sum(
        unicodedata.name(char, "").startswith(f"{script} ") for char in letters
    ) > len(letters) / 2
