"""How far back the product actually remembers one name, and where that ends.

The dossier is the product's memory of a person or an organisation, and
it was writing cheques the archive could not cash. "In the last 90 days
the dossier found 4 usable articles" reads as a finding about ninety
days whether or not anything was stored for eighty of them, and the
window is capped at a year, so nothing anywhere said what the product
holds about a name before that.

That matters most at the moment someone is about to speak. A figure
asking "has this come up before" needs the difference between no, it
has not and we cannot see that far, and only one of those is a fact.
The response pack already draws that line for a single allegation; the
dossier, which is the screen people actually read first, did not draw
it at all.

So this reports the shape of the memory rather than its contents: when
coverage of this name starts, which years are held, which years inside
that range are empty, and whether anything here could support calling
something a first. It counts what is stored. It does not fetch, and a
thin answer is the correct answer when the archive is thin.
"""

import datetime
from typing import Iterable, Optional

NOTE = (
    "This describes what the archive holds about this name, not what happened. "
    "A year with no coverage means nothing was collected for it, which is not the "
    "same as nothing having occurred."
)

# Below this a name has barely been observed, and nothing about its
# history should be stated with confidence.
SHALLOW_MONTHS = 6

# Enough continuous history that recurrence claims start to mean
# something.
DEEP_MONTHS = 24

# An interior year holding fewer than this is a hole in the record
# rather than a quiet year. Only interior years are judged: the first
# and last are partial by construction, because coverage started or
# stopped partway through them.
SPARSE_YEAR = 3


def _months_between(start: datetime.datetime, end: datetime.datetime) -> int:
    return max(0, (end.year - start.year) * 12 + end.month - start.month)


def _depth(months: int, mentions: int) -> str:
    if not mentions:
        return "none"
    if months < SHALLOW_MONTHS:
        return "shallow"
    if months < DEEP_MONTHS:
        return "partial"
    return "deep"


def _span_phrase(months: int, days: int) -> str:
    """Months reads as "0 month(s)" for anything under one, which is
    exactly the span this feature exists to describe honestly."""
    if months >= 1:
        return f"{months} month(s)"
    return f"{days} day(s)"


def _first_time_verdict(
    depth: str,
    corpus_months: Optional[int],
    entity_months: int,
    entity_days: int,
) -> tuple[bool, str]:
    """Whether the archive can support calling something a first.

    It can only ever support the weaker claim -- nothing like it in what
    we hold -- and only when what we hold goes back far enough to be
    worth saying.
    """
    if depth == "none":
        return False, (
            "Nothing is stored for this name, so the archive cannot support any "
            "statement about its history."
        )
    if depth == "shallow":
        return False, (
            f"Coverage of this name starts {_span_phrase(entity_months, entity_days)} "
            "ago. That is too recent to tell a first occurrence from the edge of the "
            "archive."
        )
    if corpus_months is not None and entity_months >= corpus_months:
        return False, (
            "Coverage of this name starts where the whole archive starts, so anything "
            "earlier is outside what was ever collected, not absent from the record."
        )
    return True, (
        f"The archive holds {_span_phrase(entity_months, entity_days)} for this name "
        "and more before it, "
        "so 'nothing like this in our records since then' is supportable. It is still a "
        "statement about stored coverage, not about what happened."
    )


def build_entity_history(
    mention_dates: Iterable[datetime.datetime],
    now: datetime.datetime,
    corpus_start: Optional[datetime.datetime] = None,
) -> dict:
    """Describe the span and shape of what is stored about one name.

    ``mention_dates`` are the dates of every stored article mentioning
    the entity, so this measures the same corpus the dossier reads
    rather than estimating from counts.
    """
    dates = sorted(date for date in mention_dates if date)
    if not dates:
        can_claim, reason = _first_time_verdict("none", None, 0, 0)
        return {
            "mentions_held": 0,
            "first_seen": None,
            "last_seen": None,
            "months_held": 0,
            "depth": "none",
            "by_year": [],
            "sparse_years": [],
            "can_support_first_time_claim": can_claim,
            "first_time_reason": reason,
            "headline": "Nothing is stored for this name yet.",
            "note": NOTE,
        }

    first_seen, last_seen = dates[0], dates[-1]
    months = _months_between(first_seen, now)
    depth = _depth(months, len(dates))

    counts: dict[int, int] = {}
    for date in dates:
        counts[date.year] = counts.get(date.year, 0) + 1
    by_year = [
        {"year": year, "mentions": counts.get(year, 0)}
        for year in range(first_seen.year, last_seen.year + 1)
    ]
    # A hole is an interior year with almost nothing in it; saying so
    # stops someone reading absence as evidence. The first and last year
    # are skipped because coverage began or ended inside them, so being
    # thin there says nothing.
    sparse_years = [
        row["year"] for row in by_year[1:-1] if row["mentions"] < SPARSE_YEAR
    ]

    corpus_months = _months_between(corpus_start, now) if corpus_start else None
    held_days = max(0, (now - first_seen).days)
    can_claim, reason = _first_time_verdict(depth, corpus_months, months, held_days)

    span = (
        f"{first_seen.date().isoformat()} to {last_seen.date().isoformat()}"
        if first_seen.date() != last_seen.date()
        else first_seen.date().isoformat()
    )
    headline = (
        f"{len(dates)} stored mention(s) spanning {span}"
        + (f", with {len(sparse_years)} thin year(s) inside that range." if sparse_years else ".")
    )

    return {
        "mentions_held": len(dates),
        "first_seen": first_seen,
        "last_seen": last_seen,
        "months_held": months,
        "depth": depth,
        "by_year": by_year,
        "sparse_years": sparse_years,
        "can_support_first_time_claim": can_claim,
        "first_time_reason": reason,
        "headline": headline,
        "note": NOTE,
    }

