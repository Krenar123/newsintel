"""A card has to say which row it is.

The political figure's risk list headed every card with the name of the
person making the claim. Two watchlist items that share one lead report
-- a figure and the topic he is tangled in, which is the ordinary case,
not an edge one -- produced two cards headed "Venko Filipce", with the
same bold claim and the same explanation paragraph under each. The only
thing telling them apart was a grey "Target:" line below the fold. On
screen it read as the same card printed twice, which is how a working
product looks broken.

Two separate failures sat in that one card and both are guarded here:
the heading that named the wrong thing, and a fallback that printed one
sentence twice when no exact extract had been preserved.
"""

import pathlib
import re

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend" / "src"
WORKSPACES = FRONTEND / "clientWorkspaces.tsx"
CARDS = FRONTEND / "cards.tsx"


def _figure_attack_card() -> str:
    """The JSX of the one card this module is about."""
    text = WORKSPACES.read_text(encoding="utf-8")
    start = text.index('className="figure-attack-card"')
    end = text.index("figure-action-row", start)
    return text[start:end]


def test_the_card_is_headed_by_the_item_it_tracks():
    block = _figure_attack_card()
    assert "<h3>{item.label}</h3>" in block, (
        "the heading is what makes one row different from the next; it has "
        "to be the tracked item, not whoever is quoted in the lead report"
    )


def test_the_critic_is_named_but_not_as_the_heading():
    block = _figure_attack_card()
    assert "Claimed by" in block, "the critic still has to be named somewhere"
    heading = re.search(r"<h3>(.*?)</h3>", block, re.S)
    assert heading is not None
    assert "attacker" not in heading.group(1), (
        "two tracked items sharing one lead report then get the same heading"
    )


def test_the_explanation_is_not_printed_twice():
    """The bold claim line and the paragraph under it are different text.

    `attackExplanation(item)` used to be both the fallback for the claim
    line and the body paragraph, so a row with no preserved allegation or
    quote rendered the identical sentence twice, once in bold.
    """
    block = _figure_attack_card()
    assert block.count("attackExplanation(item)") == 1, (
        "the claim line and the explanation paragraph fall back to the same "
        "sentence; guard the claim line so it renders only when there is one"
    )


def test_a_count_and_its_breakdown_say_what_they_count():
    """"5 attack signals" over "corruption · 5" and "competence · 5".

    The pill counts attacking articles. The chips count the same article
    once per theme it carries, so they routinely sum higher than the pill
    above them, and "signals" named neither unit. Adding the chips to ten
    was the obvious reading and it was wrong.
    """
    text = CARDS.read_text(encoding="utf-8")
    # The comment above the fix quotes the old wording to explain it.
    # Only what ships to a screen is being guarded here.
    rendered = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    assert "attack signals" not in rendered, (
        '"signals" names no unit; say what is being counted'
    )
    assert "attacking {item.attack_count === 1 ? \"report\" : \"reports\"}" in text
    themes = text.index("item.attack_categories &&")
    caption = text[themes : themes + 400]
    assert "one report can carry several" in caption, (
        "a breakdown that can sum higher than the number above it has to "
        "say so where it is read, not in a comment"
    )
