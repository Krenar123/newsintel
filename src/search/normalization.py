"""Search normalization for Macedonian Cyrillic/Latin matching."""

from __future__ import annotations

import re
import unicodedata


CYR_TO_LAT = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "ѓ": "gj",
    "е": "e",
    "ж": "zh",
    "з": "z",
    "ѕ": "dz",
    "и": "i",
    "ј": "j",
    "к": "k",
    "л": "l",
    "љ": "lj",
    "м": "m",
    "н": "n",
    "њ": "nj",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "ќ": "kj",
    "у": "u",
    "ф": "f",
    "х": "h",
    "ц": "c",
    "ч": "ch",
    "џ": "dz",
    "ш": "sh",
}

LAT_TO_CYR_DIGRAPHS = [
    ("dzh", "џ"),
    # Albanian spelling of the same sound, common in names here.
    ("xh", "џ"),
    ("gj", "ѓ"),
    ("kj", "ќ"),
    ("zh", "ж"),
    ("dz", "ѕ"),
    ("lj", "љ"),
    ("nj", "њ"),
    ("ch", "ч"),
    ("sh", "ш"),
]

LAT_TO_CYR = {
    "a": "а",
    "b": "б",
    "v": "в",
    "g": "г",
    "d": "д",
    "e": "е",
    "z": "з",
    "i": "и",
    "j": "ј",
    "k": "к",
    "l": "л",
    "m": "м",
    "n": "н",
    "o": "о",
    "p": "п",
    "r": "р",
    "s": "с",
    "t": "т",
    "u": "у",
    "f": "ф",
    "h": "х",
    "c": "ц",
}


# Albanian letters that carry meaning a bare accent-strip would lose.
# Ç is the same sound Macedonian writes ч and transliterates "ch", so it
# has to become "ch" before the cedilla is removed and leaves a bare "c"
# that no longer matches чаир / Chair / Çair.
ALBANIAN_LETTERS = {
    "ç": "ch",
    "ë": "e",
}

# Cyrillic letters whose accent is not an accent. NFKD decomposes Ѓ and Ќ
# into Г/К plus a combining acute, so stripping combining marks -- which
# is right for Latin diacritics -- silently turns them into different
# letters. Ѐ and Ѝ really are accented forms and are folded on purpose.
CYRILLIC_ACCENTED_FORMS = {
    "ѐ": "е",
    "ѝ": "и",
}

CYRILLIC_RANGE = ("\u0400", "\u04ff")


def _fold_accents(value: str) -> str:
    """Strip Latin diacritics without touching Cyrillic letters.

    Done per character so that Ѓ and Ќ survive. Decomposing the whole
    string and dropping every combining mark cannot tell a diacritic
    from a letter that Unicode happens to compose the same way.
    """
    output = []
    for char in value:
        if CYRILLIC_RANGE[0] <= char <= CYRILLIC_RANGE[1]:
            output.append(CYRILLIC_ACCENTED_FORMS.get(char, char))
            continue
        decomposed = unicodedata.normalize("NFKD", char)
        output.append("".join(ch for ch in decomposed if not unicodedata.combining(ch)))
    return "".join(output)


def normalize_text(value: str | None) -> str:
    """Lowercase, remove Latin accents, and collapse punctuation for search."""
    if not value:
        return ""
    value = unicodedata.normalize("NFC", value).lower()
    for letter, replacement in ALBANIAN_LETTERS.items():
        value = value.replace(letter, replacement)
    value = _fold_accents(value)
    value = value.replace("đ", "dz").replace("ǵ", "gj").replace("ḱ", "kj")
    return " ".join(re.sub(r"[^\w]+", " ", value, flags=re.UNICODE).split())


def cyrillic_to_latin(value: str | None) -> str:
    normalized = normalize_text(value)
    return "".join(CYR_TO_LAT.get(ch, ch) for ch in normalized)


def latin_to_cyrillic(value: str | None) -> str:
    text = normalize_text(value)
    output: list[str] = []
    index = 0
    while index < len(text):
        matched = False
        for latin, cyrillic in LAT_TO_CYR_DIGRAPHS:
            if text.startswith(latin, index):
                output.append(cyrillic)
                index += len(latin)
                matched = True
                break
        if matched:
            continue
        output.append(LAT_TO_CYR.get(text[index], text[index]))
        index += 1
    return "".join(output)


def plain_latin(value: str | None) -> str:
    """The accent-stripped reading, with no digraph expansion.

    Ç becomes ch so that Çair bridges to чаир, but people drop the
    cedilla constantly and type Cair, which that form no longer matches.
    Both readings are kept so either spelling reaches the document.
    """
    if not value:
        return ""
    stripped = unicodedata.normalize("NFKD", value.lower())
    stripped = "".join(ch for ch in stripped if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^\w]+", " ", stripped, flags=re.UNICODE).split())


def search_variants(value: str | None) -> list[str]:
    """Return unique normalized search forms for a query or stored text."""
    variants = [
        normalize_text(value),
        cyrillic_to_latin(value),
        latin_to_cyrillic(value),
        plain_latin(value),
    ]
    return [item for index, item in enumerate(variants) if item and item not in variants[:index]]


def search_blob(*values: str | None) -> str:
    """Build a stored search blob containing original, Latin, and Cyrillic forms."""
    parts: list[str] = []
    for value in values:
        parts.extend(search_variants(value))
    return " ".join(dict.fromkeys(parts))
