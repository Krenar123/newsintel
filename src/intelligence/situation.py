"""What happened, in sentences, built only from stored detections.

The summary a client reads before deciding whether to respond said
this:

    Hristijan Mickoski has 7 recent matched items across 3 sources.
    Detected 7 attack-language signals and 0 negative sentiment
    signals.

Every number in it is already on the screen beside it, and none of
them is the thing the reader needs. Who said it, what they said, which
outlet carried it and when are all stored on each detection, and none
of them appeared.

So the summary is composed from those detections instead of counted
over them. Each sentence names its source, and the ids it was built
from come back with it, because a summary nobody can trace is the one
thing this product must not produce -- the same discipline the
citations and the legal text already follow.

Nothing here generates language about the coverage. It arranges facts
the detector already extracted, which is why it works with no AI
configured and cannot drift from the evidence.
"""

import datetime
from typing import Iterable, Optional

from src import phrasebook

# How many distinct lines of attack to name before summarising the
# rest as a count. Three is about what a person holds while reading.
NAMED_THEMES = 3

# Below this the extraction is a guess, and a guess should not be put
# in a sentence as though someone said it.
NAMING_CONFIDENCE = 0.6


def _date_label(value) -> Optional[str]:
    if not value:
        return None
    if isinstance(value, str):
        try:
            value = datetime.datetime.fromisoformat(value.replace("Z", ""))
        except ValueError:
            return None
    return value.strftime("%-d %B")


def _confident(details: Iterable[dict]) -> list[dict]:
    return [
        detail for detail in details
        if detail.get("is_attack", True)
        and (detail.get("confidence") or 0) >= NAMING_CONFIDENCE
    ]


def _lead(detail: dict, target: str, language: Optional[str] = None) -> str:
    """The single most specific thing that can be said.

    The allegation field holds a sentence lifted verbatim from the
    article, not a noun phrase, so it is quoted rather than slotted
    into one of ours -- "X accused Y of <X accused Y of ...>" was the
    result of treating it as the latter.
    """
    allegation = (detail.get("allegation") or "").strip()
    outlet = detail.get("reported_by") or phrasebook.phrase(
        "situation.an_outlet", language,
    )
    when = _date_label(detail.get("published_at"))
    on = phrasebook.phrase("situation.on_date", language, date=when) if when else ""
    if allegation:
        # The quote stays verbatim -- it is somebody else's sentence,
        # lifted from the article, and translating it would be putting
        # words in an outlet's mouth. Only the frame around it moves.
        # The stop goes outside the quote when the extracted sentence
        # was clipped without one, so the next sentence does not run
        # straight on from the closing mark.
        stop = "" if allegation[-1] in ".!?" else "."
        return phrasebook.phrase(
            "situation.reported_quote", language,
            outlet=outlet, on=on, allegation=allegation, stop=stop,
        )
    attacker = detail.get("attacker")
    key = "situation.accused_by" if attacker else "situation.accused"
    return phrasebook.phrase(
        key, language, attacker=attacker, target=target, outlet=outlet, on=on,
    )


def _theme_clause(theme: str, details: list[dict]) -> str:
    outlets = list(dict.fromkeys(
        detail.get("reported_by") for detail in details if detail.get("reported_by")
    ))
    attackers = list(dict.fromkeys(
        detail.get("attacker") for detail in details if detail.get("attacker")
    ))
    who = f" ({', '.join(attackers[:2])})" if attackers else ""
    where = f" in {', '.join(outlets[:2])}" if outlets else ""
    return f"{theme.replace('_', ' ')}{who}{where}"


# `build_situation_summary` below, and the two sentences it builds
# here, are deliberately left in English. They feed the chat answer
# and the response pack, and both are English prose for reasons
# docs/PRODUCT_DIRECTION.md section D already gives: the chat answer
# needs a model rather than a dictionary, and a response pack carries
# its own reviewed mk/sq text in dedicated fields. Translating the
# frame around English prose would leave a sentence half in each.


def _spread_sentence(details: list[dict], article_count: int, source_count: int) -> str:
    if source_count <= 1:
        return (
            f"Only one outlet has carried any of this, so it is single-source: "
            f"attribute it rather than treating it as established."
        )
    return (
        f"In total {article_count} item(s) across {source_count} outlets carry this "
        f"language."
    )


def build_situation_summary(
    target: str,
    risk_item: dict,
    days: int,
) -> dict:
    """Say what happened, naming who and where, from stored detections.

    Returns the prose and the article ids behind it, so a reader can
    check any sentence and a test can prove nothing was invented.
    """
    details = risk_item.get("attack_details") or []
    confident = _confident(details)
    article_count = risk_item.get("article_count", 0)
    source_count = risk_item.get("source_count", 0)
    categories = risk_item.get("attack_categories") or {}

    if not article_count:
        return {
            "text": (
                f"Nothing matched {target} in the last {days} days. There is no "
                f"coverage here to respond to."
            ),
            "sentences": [],
            "grounded_in": [],
        }

    sentences: list[str] = []
    grounded: list[int] = []

    if confident:
        # Most confident first: the detection least likely to be wrong
        # is the one worth putting in the first sentence.
        lead = max(confident, key=lambda detail: detail.get("confidence") or 0)
        sentences.append(_lead(lead, target))
        if lead.get("article_id"):
            grounded.append(lead["article_id"])

        by_theme: dict[str, list[dict]] = {}
        for detail in confident:
            if detail is lead:
                continue
            for category in detail.get("categories") or []:
                by_theme.setdefault(category, []).append(detail)
                if detail.get("article_id") and detail["article_id"] not in grounded:
                    grounded.append(detail["article_id"])
        if by_theme:
            named = list(by_theme)[:NAMED_THEMES]
            clauses = [_theme_clause(theme, by_theme[theme]) for theme in named]
            rest = len(by_theme) - len(named)
            more = f", and {rest} other line(s)" if rest > 0 else ""
            sentences.append(
                f"Other lines in the same window: {'; '.join(clauses)}{more}."
            )
    else:
        # Coverage without a confident attribution is still coverage,
        # and saying so beats inventing an attacker.
        outlets = list(dict.fromkeys(
            detail.get("reported_by") for detail in details if detail.get("reported_by")
        ))
        themes = ", ".join(key.replace("_", " ") for key in list(categories)[:NAMED_THEMES])
        where = f" in {', '.join(outlets[:3])}" if outlets else ""
        sentences.append(
            f"{target} appears in coverage using {themes or 'critical'} language{where}, "
            f"but no attacker could be identified confidently enough to name."
            if (themes or outlets) else
            f"{target} appears in {article_count} stored item(s) with no attack language detected."
        )
        grounded.extend(
            detail["article_id"] for detail in details[:5] if detail.get("article_id")
        )

    sentences.append(_spread_sentence(details, article_count, source_count))

    return {
        "text": " ".join(sentences),
        "sentences": sentences,
        # Every id a sentence above was built from.
        "grounded_in": grounded,
    }

SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "none": 4}


def build_brief_summary(
    watchlist_size: int,
    risk_items: list[dict],
    article_count: int,
    source_count: int,
    days: int,
    language: Optional[str] = None,
) -> dict:
    """The same treatment across a whole watchlist.

    The daily brief said "Found 7 relevant items across 3 sources for
    this political_figure client. 0 high-priority risk signals need
    review." -- three numbers and a client type, which is what the
    reader is holding the page to find out past.

    A figure watches one name and an agency watches a dozen, so this
    leads with the most serious thing anyone actually said, names the
    other tracked subjects that moved, and counts only the ones that
    did not.
    """
    if not article_count:
        return {
            "text": phrasebook.counted(
                "situation.nothing_matched", watchlist_size, language, days=days,
            ),
            "sentences": [],
            "grounded_in": [],
        }

    active = [item for item in risk_items if item.get("article_count")]
    ranked = sorted(
        active,
        key=lambda item: (
            SEVERITY_RANK.get(item.get("severity", "none"), 9),
            -(item.get("attack_count") or 0),
        ),
    )

    sentences: list[str] = []
    grounded: list[int] = []

    lead_item = next(
        (item for item in ranked if _confident(item.get("attack_details") or [])),
        None,
    )
    if lead_item:
        details = _confident(lead_item["attack_details"])
        lead = max(details, key=lambda detail: detail.get("confidence") or 0)
        label = lead_item.get("label") or phrasebook.phrase(
            "situation.a_tracked_subject", language,
        )
        sentences.append(f"{label}: {_lead(lead, label, language)}")
        if lead.get("article_id"):
            grounded.append(lead["article_id"])
    # Whatever the opening sentence has already named. "Also active"
    # means the subjects the lead did not cover, and with no confident
    # attack to lead on, `lead_item` is None and every ranked subject
    # counted as an "other" -- so a figure watching one name read
    # "Coverage matched Христијан Мицкоски ... Also active: Христијан
    # Мицкоски." One subject, named twice, in the sentence that is
    # supposed to say what else moved.
    named: list[dict] = []
    if lead_item:
        named = [lead_item]
    elif ranked:
        named = ranked[:3]
        labels = ", ".join(item.get("label", "?") for item in named)
        sentences.append(phrasebook.phrase(
            "situation.no_attacker_named", language, labels=labels,
        ))

    others = [
        item for item in ranked
        if not any(item is already for already in named)
    ]
    if others:
        clauses = []
        for item in others[:NAMED_THEMES]:
            themes = list(item.get("attack_categories") or {})
            theme_text = (
                f" ({', '.join(theme.replace('_', ' ') for theme in themes[:2])})"
                if themes else ""
            )
            clauses.append(f"{item.get('label', '?')}{theme_text}")
            for detail in _confident(item.get("attack_details") or [])[:1]:
                if detail.get("article_id") and detail["article_id"] not in grounded:
                    grounded.append(detail["article_id"])
        rest = len(others) - len(clauses)
        more = (
            phrasebook.phrase("situation.and_more", language, rest=rest)
            if rest > 0 else ""
        )
        sentences.append(phrasebook.phrase(
            "situation.also_active", language,
            clauses="; ".join(clauses), more=more,
        ))

    quiet = watchlist_size - len(active)
    if quiet > 0:
        sentences.append(phrasebook.counted(
            "situation.quiet_subjects", quiet, language,
        ))

    # "7 item(s) across 3 outlet(s)" was the English, and neither
    # Macedonian nor Albanian has a bracketed plural to copy. Both
    # forms are written out, which also reads better in English.
    sentences.append(phrasebook.counted(
        "situation.totals", article_count, language,
        outlets=phrasebook.counted("situation.outlets", source_count, language),
    ))

    return {
        "text": " ".join(sentences),
        "sentences": sentences,
        "grounded_in": grounded,
    }
