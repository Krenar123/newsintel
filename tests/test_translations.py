"""The interface in Macedonian and Albanian, checked for the gaps.

docs/PRODUCT_DIRECTION.md gap D: an Albanian-speaking party is a
natural Defence client and will not use an English dashboard. The note
said to translate once the frontend was one screen rather than five
persona workspaces; that happened on 27 November.

What can go wrong with a dictionary is narrow and dull, which is why
it is worth a test rather than a careful read:

  a key present in English and missing elsewhere renders in English,
  silently, for the reader who needed it most;
  a placeholder lost in translation -- {count}, {days} -- takes the
  number out of the sentence and leaves "mentions in days";
  a phrase with plural forms in one language and not another throws
  at render time rather than at review time.

The translations are Claude's, not a native speaker's. These tests
check that they are complete and well-formed. They cannot check that
they are good, and nobody should read a passing run as saying so.
"""

import re
from pathlib import Path

import pytest

I18N = Path(__file__).resolve().parent.parent / "frontend" / "src" / "i18n.ts"
SOURCE = I18N.read_text(encoding="utf-8")

LANGUAGES = ("en", "mk", "sq")

#: Below this the parser has stopped understanding the file rather
#: than the file having fewer strings, and every assertion below would
#: pass vacuously.
MINIMUM_KEYS = 30


STRING = r'"(?:[^"\\]|\\.)*"'
#: `{ one: "...", other: "..." }`. The inner quotes matter: a naive
#: `\{[^}]*\}` stops at the first brace, which is the one inside
#: "{count} mentions", and every plural phrase then parses as broken.
PLURAL = rf"\{{\s*one:\s*{STRING},\s*other:\s*{STRING}\s*\}}"
ENTRY = re.compile(rf'"(?P<key>[\w.]+)":\s*(?P<value>{PLURAL}|{STRING})')


def _dictionary(name: str) -> dict[str, object]:
    """Pull one `const xx: Dictionary = { ... }` out of the module.

    A parser rather than an import because the suite is Python and the
    dictionary is TypeScript. It understands exactly the two shapes
    the file uses -- a string and `{ one, other }` -- and the key
    count is asserted below, so a third shape fails the suite instead
    of being quietly skipped.
    """
    match = re.search(
        rf"^const {name}: Dictionary = \{{(.*?)^\}};", SOURCE, re.S | re.M,
    )
    assert match, f"could not find the {name} dictionary in i18n.ts"
    entries: dict[str, object] = {}
    for entry in ENTRY.finditer(match.group(1)):
        value = entry.group("value")
        if value.startswith("{"):
            one, other = re.findall(STRING, value)
            entries[entry.group("key")] = {
                "one": one[1:-1], "other": other[1:-1],
            }
        else:
            entries[entry.group("key")] = value[1:-1]
    return entries


DICTIONARIES = {name: _dictionary(name) for name in LANGUAGES}


def _forms(value: object) -> list[str]:
    return list(value.values()) if isinstance(value, dict) else [str(value)]


def _placeholders(value: object) -> set[str]:
    found: set[str] = set()
    for form in _forms(value):
        found.update(re.findall(r"\{(\w+)\}", form))
    return found


def test_the_parser_understood_the_file():
    """Every assertion below is vacuous if this is wrong."""
    assert len(DICTIONARIES["en"]) >= MINIMUM_KEYS, len(DICTIONARIES["en"])


@pytest.mark.parametrize("language", ["mk", "sq"])
def test_no_string_is_missing_from_a_language(language):
    """A missing key falls back to English at runtime, which is the
    failure this exists to make loud: the reader who needed the
    translation is the one who does not get it."""
    missing = sorted(set(DICTIONARIES["en"]) - set(DICTIONARIES[language]))
    assert not missing, f"{language} is missing: {missing}"


@pytest.mark.parametrize("language", ["mk", "sq"])
def test_no_language_has_a_key_english_does_not(language):
    """A key only in Macedonian is one nothing renders."""
    extra = sorted(set(DICTIONARIES[language]) - set(DICTIONARIES["en"]))
    assert not extra, f"{language} has keys English does not: {extra}"


@pytest.mark.parametrize("language", ["mk", "sq"])
def test_placeholders_survive_translation(language):
    """A lost {count} takes the number out of the sentence and leaves
    "mentions in days"."""
    wrong = []
    for key, english in DICTIONARIES["en"].items():
        translated = DICTIONARIES[language].get(key)
        if translated is None:
            continue
        if _placeholders(english) != _placeholders(translated):
            wrong.append(
                f"{key}: en has {sorted(_placeholders(english))}, "
                f"{language} has {sorted(_placeholders(translated))}"
            )
    assert not wrong, wrong


@pytest.mark.parametrize("language", ["mk", "sq"])
def test_a_phrase_with_plurals_has_them_in_every_language(language):
    """Resolving a plural category against a plain string would hand
    React `undefined` at render time rather than failing here."""
    wrong = [
        key for key, english in DICTIONARIES["en"].items()
        if isinstance(english, dict)
        and not isinstance(DICTIONARIES[language].get(key), dict)
    ]
    assert not wrong, f"{language} needs one/other for: {wrong}"


@pytest.mark.parametrize("language", ["mk", "sq"])
def test_the_translation_is_not_just_the_english(language):
    """A copied line is an untranslated line that no completeness
    check would catch. A handful are legitimately identical -- a
    product name, a bare number -- so this allows a few rather than
    none, and fails when a language is mostly English."""
    identical = [
        key for key, english in DICTIONARIES["en"].items()
        if _forms(english) == _forms(DICTIONARIES[language].get(key, ""))
    ]
    assert len(identical) <= 2, f"{language} is still English for: {identical}"


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_language_names_its_own_weekdays_and_months(language):
    """Intl was the obvious way to do this and silently did not: a
    Chrome built with small ICU answers supportedLocalesOf(["mk"])
    with an empty array and formats as en-US without raising. The
    status line opens with the weekday."""
    for name, expected in (("WEEKDAYS", 7), ("MONTHS", 12), ("SHORT_MONTHS", 12)):
        block = re.search(rf"const {name}: Record<Language, string\[\]> = \{{(.*?)^\}};",
                          SOURCE, re.S | re.M)
        assert block, f"{name} is gone from i18n.ts"
        row = re.search(rf"\b{language}: \[(.*?)\],\n", block.group(1), re.S)
        assert row, f"{name} has no {language}"
        names = re.findall(r'"([^"]+)"', row.group(1))
        assert len(names) == expected, f"{name}.{language} has {len(names)}, not {expected}"
        assert all(names), f"{name}.{language} has an empty name"


def test_the_client_screen_has_no_hardcoded_english_left():
    """The point of the dictionary is that nothing bypasses it."""
    screen = (I18N.parent / "clientDashboard.tsx").read_text(encoding="utf-8")
    # Strings that reach a reader: a placeholder, or JSX text.
    leftovers = re.findall(r'placeholder="([^"]{4,})"', screen)
    leftovers += [
        text.strip() for text in re.findall(r">\s*([A-Z][a-z]+(?: [a-z]+){2,})\s*<", screen)
    ]
    assert not leftovers, f"not translated: {leftovers}"
