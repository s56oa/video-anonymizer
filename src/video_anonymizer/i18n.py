"""Texts of the window and of the HTML review: one JSON file per language in `locales/`, all with the same keys.

To add a language, copy `en.json` to `<code>.json` and translate the values; it is then picked up by itself. Keep
`{placeholders}` and `[K]` keyboard keys. `_name` is shown in the language menu, `_locale` formats numbers.
The command line and errors of the processing core stay English.
"""
import json
from functools import cache
from pathlib import Path

FOLDER = Path(__file__).parent / "locales"
FALLBACK = "en"


@cache
def languages() -> tuple[str, ...]:
    return tuple(sorted((p.stem for p in FOLDER.glob("*.json")), key=lambda c: (c != "sl", c)))  # Slovenian first


@cache
def texts(lang: str) -> dict[str, str]:
    return json.loads((FOLDER / f"{lang}.json").read_text(encoding="utf-8"))


def say(lang: str, key: str, **values) -> str:
    text = texts(lang)[key]
    for name, value in values.items():
        text = text.replace(f"{{{name}}}", str(value))
    return text


def for_page(prefix: str) -> str:
    """The texts a page needs, for every language, as JSON that is safe inside <script>."""
    out = {c: {k: v for k, v in texts(c).items() if k.startswith((prefix, "_"))} for c in languages()}
    return json.dumps(out, ensure_ascii=False).replace("</", "<\\/")


def pick(preferred: list[str]) -> str:
    """The first of the user's preferred languages ("sl-SI", "en_GB", ...) that we have."""
    for tag in preferred:
        code = tag.replace("_", "-").split("-")[0].lower()
        if code in languages():
            return code
    return FALLBACK


def system_language() -> str:
    try:
        from Foundation import NSLocale
        return pick(list(NSLocale.preferredLanguages()))
    except ImportError:
        return FALLBACK
