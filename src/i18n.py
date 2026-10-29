"""The languages a client account can be served in, and how drafts label them."""

LANGUAGE_NAMES = {"en": "English", "mk": "Macedonian", "sq": "Albanian"}

DEFAULT_LANGUAGE = "en"

# Response drafts carry their own text plus any reviewed translations.
TRANSLATION_FIELDS = (("mk_text", "mk"), ("sq_text", "sq"))


def language_name(code: str) -> str:
    return LANGUAGE_NAMES.get((code or DEFAULT_LANGUAGE).lower(), LANGUAGE_NAMES[DEFAULT_LANGUAGE])


def draft_language(draft: dict) -> str:
    return str(draft.get("language") or DEFAULT_LANGUAGE).lower()


def draft_primary_label(draft: dict) -> str:
    """Name the language of the draft's own text, which is not always English."""
    return f"{language_name(draft_language(draft))} draft"


def draft_translations(draft: dict):
    """Yield (label, text) for every reviewed translation the draft carries."""
    primary = draft_language(draft)
    for field, code in TRANSLATION_FIELDS:
        text = draft.get(field)
        if text and code != primary:
            yield f"{LANGUAGE_NAMES[code]} working draft", str(text)
