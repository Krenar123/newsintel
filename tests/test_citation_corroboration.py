"""Three citations are not three sources if they are one story.

A citation list reads as a count of independent confirmations. When
all of them published inside the hour of the first report, it is one
story reaching several desks, and a client counting them counts wrong
-- a journalist about to repeat it, and equally a figure deciding how
worried to be.

The verification desk already drew this line for stories. These tests
hold it for the citations every role is handed.
"""

import datetime

import pytest

from src.intelligence.grounding import build_citation_pack
from src.intelligence.verification import INDEPENDENT_GAP_MINUTES

FIRST = datetime.datetime(2026, 10, 28, 9, 0, 0)


def item(source, minutes_after=0, **overrides):
    base = {
        "article_id": abs(hash(source + str(minutes_after))) % 9999,
        "claim": f"{source} report",
        "source_name": source,
        "published_at": (FIRST + datetime.timedelta(minutes=minutes_after)).isoformat(),
        "url": f"https://{source.lower()}.test/a",
    }
    base.update(overrides)
    return base


def marks(citations):
    return {c["source_name"]: c["corroboration"] for c in citations}


def test_outlets_publishing_together_are_marked_as_one_story():
    pack = build_citation_pack([item("Telma"), item("Sitel", 20), item("Kanal5", 45)])

    assert marks(pack) == {
        "Telma": "first_report",
        "Sitel": "same_moment",
        "Kanal5": "same_moment",
    }


def test_a_burst_is_found_anywhere_in_the_list_not_only_at_the_start():
    """Measuring from the pack's earliest item put a genuine
    seventeen-minute burst three hours later into the same bucket as
    everything else, hiding the one thing this looks for."""
    pack = build_citation_pack([
        item("Telma", 0),
        item("Telma", 220), item("Sitel", 228), item("Kanal5", 237),
    ])
    assert [c["corroboration"] for c in pack[1:]] == [
        "first_report", "same_moment", "same_moment",
    ]
    assert pack[0]["corroboration"] == "standalone"


def test_an_article_on_its_own_is_not_called_corroborated_or_contradicted():
    """Across weeks and several allegations, timing cannot tell a
    second check from a separate development."""
    pack = build_citation_pack([item("Telma"), item("Sitel", 4000)])

    assert set(marks(pack).values()) == {"standalone"}
    assert "the timing does not answer" in pack[0]["safe_use"]


def test_one_outlet_publishing_twice_quickly_is_not_two_sources():
    """An outlet updating its own story is one source, however many
    times it posts."""
    pack = build_citation_pack([item("Telma", 0), item("Telma", 15)])

    assert set(marks(pack).values()) == {"standalone"}


def test_the_boundary_belongs_to_the_later_side():
    pack = build_citation_pack([item("Telma"), item("Sitel", INDEPENDENT_GAP_MINUTES + 1)])

    assert set(marks(pack).values()) == {"standalone"}


def test_the_safe_use_note_says_which_it_is():
    pack = build_citation_pack([item("Telma"), item("Sitel", 10)])
    notes = {c["source_name"]: c["safe_use"] for c in pack}

    assert "earliest of several outlets" in notes["Telma"]
    assert "may be the same copy rather than a second check" in notes["Sitel"]


def test_a_citation_without_a_time_is_not_guessed_about():
    pack = build_citation_pack([item("Telma"), item("Sitel", published_at=None)])

    assert marks(pack)["Sitel"] == "unknown"


def test_a_pack_with_no_times_at_all_is_all_unknown():
    pack = build_citation_pack([
        item("Telma", published_at=None), item("Sitel", published_at=None),
    ])

    assert set(marks(pack).values()) == {"unknown"}


def test_the_original_guidance_is_kept_not_replaced():
    """The corroboration note is added to the existing warning, not
    instead of it."""
    pack = build_citation_pack([item("Telma")])

    assert "Do not turn it into a proven fact" in pack[0]["safe_use"]
    assert "the timing does not answer" in pack[0]["safe_use"]


def test_labels_and_urls_are_untouched():
    pack = build_citation_pack([item("Telma"), item("Sitel", 200)])

    assert [c["label"] for c in pack] == ["S1", "S2"]
    assert pack[0]["url"] == "https://telma.test/a"


def test_an_empty_pack_is_not_an_error():
    assert build_citation_pack([]) == []


def test_the_threshold_is_not_restated_in_this_module():
    """Two copies of a timing rule drift. grounding imports it."""
    import pathlib

    source = (
        pathlib.Path(__file__).resolve().parents[1]
        / "src" / "intelligence" / "grounding.py"
    ).read_text(encoding="utf-8")

    # Matched on the import, not on how it is wrapped: this pinned a
    # single-line form and broke when a second name joined it.
    import ast

    imported = {
        alias.name
        for node in ast.parse(source).body
        if isinstance(node, ast.ImportFrom)
        and node.module == "src.intelligence.verification"
        for alias in node.names
    }
    assert "INDEPENDENT_GAP_MINUTES" in imported, imported
    assert f"= {INDEPENDENT_GAP_MINUTES}" not in source
