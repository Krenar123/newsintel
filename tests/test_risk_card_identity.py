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

The political figure's workspace was deleted on 27 November 2026 when the five persona screens collapsed into one chat-first dashboard (docs/PRODUCT_DIRECTION.md section 1). What that component did is recorded above; the tests that read its JSX are gone with it.

What survives here is the card a client still sees -- cards.tsx RiskCard,
now reached from Alerts -- and the one defect that card shares with the
deleted one: a count and a breakdown that do not say what they count.
"""

import pathlib
import re

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend" / "src"
CARDS = FRONTEND / "cards.tsx"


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
