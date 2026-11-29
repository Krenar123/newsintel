# -*- coding: utf-8 -*-
"""The phrasebook is complete, consistent, and actually in three languages.

These check the shape of the translations, never their quality. No
test can tell whether `средна покриеност` is what a Macedonian editor
would write; a passing run here means every key exists in all three
languages, no placeholder was lost or invented on the way across, and
nothing was left sitting in English. The review by a speaker of each
is docs/OWNER_ACTIONS.md section 6f.

Modelled on tests/test_translations.py, which does the same job for
the interface strings, for the same reason: a missing key prints the
English, and English in the middle of a Macedonian sentence is the
defect this exists to prevent.
"""

import re
import string

import pytest

from src import phrasebook
from src.phrasebook import LANGUAGES, PHRASES, MissingPhrase, phrase

#: Keys whose text is the same in every language on purpose.
DELIBERATELY_IDENTICAL = {
    # A name, a colon, and the line that follows it. There is nothing
    # here to translate, and inventing a difference would be worse.
    "headline.for_client",
}


def placeholders(template: str) -> set[str]:
    return {
        field for _, field, _, _ in string.Formatter().parse(template) if field
    }


@pytest.mark.parametrize("key", sorted(PHRASES))
def test_every_phrase_exists_in_every_language(key):
    missing = [code for code in LANGUAGES if not (PHRASES[key].get(code) or "").strip()]

    assert not missing, f"{key} has no text for {missing}"


@pytest.mark.parametrize("key", sorted(PHRASES))
def test_no_placeholder_is_lost_or_invented_in_translation(key):
    """A dropped `{label}` silently removes the name from the sentence;
    an invented one raises KeyError in front of a client."""
    expected = placeholders(PHRASES[key]["en"])

    for code in LANGUAGES:
        assert placeholders(PHRASES[key][code]) == expected, (
            f"{key} [{code}] has {placeholders(PHRASES[key][code])}, "
            f"English has {expected}"
        )


@pytest.mark.parametrize("key", sorted(PHRASES))
def test_nothing_was_left_in_english(key):
    """The failure this is really about: a key added later in English
    only, shipping an English sentence to a Macedonian reader."""
    if key in DELIBERATELY_IDENTICAL:
        return
    english = PHRASES[key]["en"]

    for code in ("mk", "sq"):
        assert PHRASES[key][code] != english, (
            f"{key} [{code}] is still the English text"
        )


def test_the_macedonian_is_in_cyrillic():
    """Not a quality check -- a check that the column is not Albanian
    or English pasted into the wrong slot, which a copy-paste does."""
    latin_only = []
    for key, entry in PHRASES.items():
        if key in DELIBERATELY_IDENTICAL:
            continue
        text = entry["mk"]
        letters = [ch for ch in text if ch.isalpha()]
        if letters and not any("Ѐ" <= ch <= "ӿ" for ch in letters):
            latin_only.append(key)

    assert not latin_only, f"Macedonian with no Cyrillic in it: {latin_only}"


def test_the_albanian_is_not_the_macedonian():
    same = [
        key for key, entry in PHRASES.items()
        if key not in DELIBERATELY_IDENTICAL and entry["sq"] == entry["mk"]
    ]

    assert not same, f"Albanian identical to Macedonian: {same}"


@pytest.mark.parametrize("stem", [
    "action.research", "action.assessment", "action.reader", "action.defence",
    "headline.research", "headline.assessment", "headline.signal",
])
def test_every_severity_table_is_whole(stem):
    """`by_severity` falls back to `.none`, so a missing middle key
    would quietly downgrade a critical row to "nothing here"."""
    for severity in phrasebook.SEVERITIES:
        key = f"{stem}.{severity}"
        if key in PHRASES:
            continue
        # The defence table names two of its own, deliberately.
        assert stem == "action.defence" and severity in ("low",), key


@pytest.mark.parametrize("stem", [
    "headline.matches", "headline.matches.read", "situation.quiet_subjects",
    "digest.headline.counted", "digest.count", "digest.outlets",
    "digest.confirmed", "digest.single",
    "situation.nothing_matched", "situation.totals", "situation.outlets",
])
def test_every_counted_phrase_has_both_forms(stem):
    assert f"{stem}.one" in PHRASES, stem
    assert f"{stem}.many" in PHRASES, stem


def test_no_phrase_prints_an_enum_value_at_a_reader():
    """"No stored articles matched this political_party watchlist" was
    a real sentence on a real screen: a database enum, in English,
    inside a line about somebody's own account. Checked across all
    three languages here rather than through one account's brief,
    because an account only ever reads one of them."""
    from src.models.database import ClientType, EntityType, WatchlistItemType

    # Only the values with an underscore in them. `source`,
    # `opponent`, `person` and `event` are enum values *and* ordinary
    # words, and the sentences are allowed to use the words; nothing
    # but a leaked identifier ever reads `political_party`.
    values = {
        item.value
        for enum in (ClientType, WatchlistItemType, EntityType)
        for item in enum
        if "_" in item.value
    }
    assert "political_party" in values, "the case this was written for"
    offenders = [
        (key, code, value)
        for key, entry in PHRASES.items()
        for code in LANGUAGES
        for value in values
        if value in entry[code]
    ]

    assert not offenders, f"enum values printed at a reader: {offenders}"


def test_an_unknown_language_is_served_english_not_an_error():
    """A client row can hold anything. A brief in the wrong language is
    still a brief; a 500 is not."""
    assert phrase("action.reader.none", "de") == PHRASES["action.reader.none"]["en"]
    assert phrase("action.reader.none", None) == PHRASES["action.reader.none"]["en"]
    assert phrase("action.reader.none", "") == PHRASES["action.reader.none"]["en"]


def test_an_unknown_key_says_what_to_do_about_it():
    with pytest.raises(MissingPhrase) as raised:
        phrase("action.reader.nonexistent", "mk")

    assert "src/phrasebook.py" in str(raised.value)


def test_a_counted_phrase_picks_its_form():
    assert "1" in phrasebook.counted("digest.outlets", 1, "mk")
    assert phrasebook.counted("digest.outlets", 1, "mk") != \
        phrasebook.counted("digest.outlets", 4, "mk")


def test_severity_falls_back_to_none_rather_than_raising():
    assert phrasebook.severity_key("action.reader", "nonsense") == "action.reader.none"
    assert phrasebook.severity_key("action.reader", None) == "action.reader.none"
