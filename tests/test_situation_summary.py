"""A summary that says what happened, not how many things happened.

What a client read before deciding whether to respond:

    Hristijan Mickoski has 7 recent matched items across 3 sources.
    Detected 7 attack-language signals and 0 negative sentiment
    signals.

Every number is already on the screen beside it, and none is the thing
the reader needs. Who said it, what they said, which outlet and when
were all stored on each detection and none of them appeared.

The rule these tests hold: every clause traces to a stored detection,
and nothing is named that the detector was not confident about.
"""

import pytest

from src.intelligence.situation import (
    NAMING_CONFIDENCE,
    build_situation_summary,
)

TARGET = "Hristijan Mickoski"


def detail(
    attacker="Venko Filipce", allegation="corruption in the road tender",
    outlet="Telma", published_at="2026-10-28T09:00:00", confidence=0.95,
    categories=("corruption",), article_id=1, is_attack=True,
):
    return {
        "attacker": attacker,
        "target": TARGET,
        "allegation": allegation,
        "reported_by": outlet,
        "published_at": published_at,
        "confidence": confidence,
        "categories": list(categories),
        "article_id": article_id,
        "is_attack": is_attack,
    }


def risk(details=(), **overrides):
    base = {
        "attack_details": list(details),
        "article_count": overrides.pop("article_count", len(details) or 1),
        "source_count": overrides.pop("source_count", 2),
        "attack_categories": overrides.pop("attack_categories", {}),
    }
    base.update(overrides)
    return base


def build(details=(), days=30, **overrides):
    return build_situation_summary(TARGET, risk(details, **overrides), days)


def test_the_lead_quotes_the_article_and_attributes_it():
    """The allegation field is a sentence lifted verbatim from the
    article. Slotting it into "X accused Y of ..." produced "Venko
    Filipce accused Mickoski of Venko Filipce accused Mickoski of..."
    -- so it is quoted and attributed instead."""
    result = build([detail(allegation="Venko Filipce accused Mickoski of corruption.")])

    assert 'Telma reported on 28 October: "Venko Filipce accused Mickoski of corruption."' \
        in result["text"]


def test_the_lead_falls_back_when_no_sentence_was_extracted():
    result = build([detail(allegation=None)])

    assert "Venko Filipce accused Hristijan Mickoski. Telma carried it on 28 October." \
        in result["text"]


def test_the_most_confident_detection_leads():
    """The sentence most likely to be wrong should not be the first one
    a client reads."""
    result = build([
        detail(allegation="Weak claim.", confidence=0.65, article_id=1),
        detail(allegation="Strong claim.", confidence=0.95, article_id=2),
    ])

    assert '"Strong claim."' in result["sentences"][0]


def test_a_low_confidence_attacker_is_never_named():
    """Putting a guess in a sentence reads as though someone said it."""
    result = build([detail(attacker="Maybe Someone", confidence=NAMING_CONFIDENCE - 0.1)])

    assert "Maybe Someone" not in result["text"]
    assert "no attacker could be identified confidently enough to name" in result["text"]


def test_other_lines_are_named_with_their_attackers_and_outlets():
    result = build([
        detail(article_id=1),
        detail(attacker="Bujar Osmani", allegation="nepotism", outlet="Sitel",
               categories=("ethics_nepotism",), article_id=2),
    ])

    assert "Other lines in the same window:" in result["text"]
    assert "ethics nepotism (Bujar Osmani) in Sitel" in result["text"]


def test_many_lines_are_summarised_after_the_first_few():
    details = [detail(article_id=1)] + [
        detail(attacker=f"Person {i}", categories=(f"theme_{i}",), article_id=i + 2)
        for i in range(5)
    ]
    result = build(details)

    assert "other line(s)." in result["text"]


def test_single_source_coverage_is_called_out():
    result = build([detail()], source_count=1)

    assert "single-source" in result["text"]
    assert "attribute it rather than treating it as established" in result["text"]


def test_spread_is_stated_when_more_than_one_outlet_carries_it():
    result = build([detail()], article_count=7, source_count=3)

    assert "7 item(s) across 3 outlets" in result["text"]


def test_every_sentence_traces_to_a_stored_article():
    result = build([
        detail(article_id=11),
        detail(attacker="Bujar Osmani", categories=("ethics_nepotism",), article_id=22),
    ])

    assert result["grounded_in"] == [11, 22]


def test_nothing_matched_says_there_is_nothing_to_respond_to():
    result = build([], article_count=0)

    assert "Nothing matched Hristijan Mickoski in the last 30 days" in result["text"]
    assert result["grounded_in"] == []


def test_coverage_with_no_attack_language_is_not_dressed_up():
    result = build(
        [detail(attacker=None, allegation=None, confidence=0.2, categories=())],
        attack_categories={},
    )

    assert (
        "no attack language detected" in result["text"]
        or "no attacker could be identified" in result["text"]
    )


def test_a_rejected_detection_is_not_summarised():
    """A reviewer marked it not an attack; it must not reappear in prose."""
    result = build([detail(is_attack=False, attacker="Cleared Person")])

    assert "Cleared Person" not in result["text"]


def test_a_missing_date_does_not_leave_a_dangling_clause():
    result = build([detail(published_at=None)])

    assert "Telma reported:" in result["text"]
    assert " on :" not in result["text"]


def test_an_unparseable_date_is_dropped_rather_than_printed():
    result = build([detail(published_at="not a date")])

    assert "not a date" not in result["text"]


# -- Across a whole watchlist -------------------------------------------

from src.intelligence.situation import build_brief_summary  # noqa: E402


def item(label, severity="high", details=(), categories=None, article_count=None):
    return {
        "label": label,
        "severity": severity,
        "attack_details": list(details),
        "attack_categories": categories or {},
        "attack_count": len(details),
        "article_count": article_count if article_count is not None else (len(details) or 1),
    }


def brief(items, watchlist_size=None, article_count=7, source_count=3, days=1):
    return build_brief_summary(
        watchlist_size if watchlist_size is not None else len(items),
        items, article_count, source_count, days,
    )


def test_the_brief_leads_with_the_most_serious_thing_anyone_said():
    result = brief([
        item("Quiet Name", severity="low"),
        item("Loud Name", severity="critical", details=[detail(allegation="A serious claim.")]),
    ])

    assert result["sentences"][0].startswith("Loud Name:")
    assert '"A serious claim."' in result["sentences"][0]


def test_other_active_subjects_are_named_with_their_themes():
    result = brief([
        item("Lead", severity="critical", details=[detail()]),
        item("Second", severity="high", categories={"corruption": 2}),
    ])

    assert "Also active: Second (corruption)." in result["text"]


def test_quiet_subjects_are_counted_not_listed():
    """An agency with ten names wants to know which three moved."""
    result = brief(
        [item("Lead", details=[detail()])],
        watchlist_size=10,
    )

    # "subject(s)" was a bracketed plural standing in for both
    # forms. Neither Macedonian nor Albanian has one to copy, so
    # the phrasebook writes each form out -- which reads better in
    # English too.
    assert "9 tracked subjects had no coverage in this window." in result["text"]


def test_the_quiet_count_uses_the_watchlist_not_the_risk_items():
    """Risk items exclude subjects with no signal, which are exactly
    the ones this line exists to report."""
    result = brief([item("Lead", details=[detail()])], watchlist_size=1)

    assert "had no coverage" not in result["text"]


def test_nothing_at_all_says_so_without_counts_of_nothing():
    result = brief([], watchlist_size=4, article_count=0)

    assert "Nothing matched this watchlist in the last 1 days" in result["text"]
    assert "4 tracked subjects, no coverage." in result["text"]


def test_coverage_with_no_confident_attacker_is_not_dressed_up():
    result = brief([
        item("Name", details=[detail(confidence=0.2)], categories={"corruption": 1}),
    ])

    assert "no attacker identified confidently enough to name" in result["text"]


def test_the_brief_is_traceable_too():
    result = brief([
        item("Lead", severity="critical", details=[detail(article_id=9)]),
        item("Second", severity="high", details=[detail(article_id=12)]),
    ])

    assert result["grounded_in"] == [9, 12]


@pytest.mark.parametrize("allegation,expected_tail", [
    ("A claim without a stop", '"A claim without a stop".'),
    ("A claim with one.", '"A claim with one."'),
    ("A clipped claim...", '"A clipped claim..."'),
])
def test_the_quote_is_not_altered_but_the_sentence_still_ends(allegation, expected_tail):
    """The extracted sentence is verbatim and sometimes clipped without
    a stop, which ran the next sentence straight on from the quote."""
    result = build([detail(allegation=allegation)])

    assert expected_tail in result["sentences"][0]
