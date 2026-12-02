# -*- coding: utf-8 -*-
"""The weekly brief's own words, in the reader's language.

Section R gave the free brief a public page and left its prose in
English, so a Macedonian reader got a Macedonian page wrapped round
an English brief.

**This renders; it does not translate.** The sentences were already
translated: `src/delivery/brief_email.py` has carried the opening,
the spread line, the disclaimer and the month names in all three
languages since the newsletter shipped, and has been sending them to
subscribers. What was missing was a caller for the page. A first
pass here added a second copy of those sentences to the phrasebook,
which is how a product comes to say `портал` in the email and
`медиум` on the page for the same line -- one thing rendered two
ways, which this codebase has been bitten by before. One table, two
callers.

**Rendered on the way out, not on the way in.** A subscriber's
language is a column on `brief_subscribers` and the public page has
a switcher, so the language is not known when the brief is written;
composing three copies would also mean a wording fix reached only
briefs written after it.
"""

from __future__ import annotations

from typing import Any, Optional

from src import phrasebook
from src.delivery import brief_email


def rendered(payload: dict[str, Any], language: Optional[str] = None) -> dict[str, Any]:
    """The brief's prose, for a reader of this language.

    Only the parts that are words. The caller merges this over the
    stored payload, so what is not ours to translate -- the story
    titles, which are the outlets' own headlines, and the citations
    -- comes through exactly as collected.
    """
    language = brief_email.normalise_language(
        phrasebook.resolve_language(language)
    )
    words = brief_email.chrome(language)

    window = (
        brief_email.window_label(payload, language)
        or str(payload.get("window_label") or "")
    )
    stories = [
        {**story, "spread": brief_email.spread_sentence(story, words)}
        for story in (payload.get("stories") or [])
    ]
    return {
        "language": language,
        "window_label": window,
        # The one line the email never needed: its subject is its own
        # sentence, so nothing had translated the brief's headline.
        "headline": phrasebook.phrase("weekly.headline", language, window=window),
        "opening": brief_email.opening_sentence(payload, words, language),
        "stories": stories,
        "disclaimer": words["disclaimer"],
    }
