"""What a journalist is about to repeat that nobody has independently confirmed.

Every other role asks what happened. A journalist's first question before
publishing is narrower and more dangerous to get wrong: of the stories in
my scope, which ones am I taking on trust? The product could already say
how many outlets carried a story and how fast it travelled, but not
whether those outlets had confirmed anything.

They usually have not. Five portals running the same copy within twenty
minutes is one story, not five confirmations, and counting sources treats
it as the strongest item on the page when it is the weakest. So this desk
separates outlets that published in the first moments -- which is what
syndication looks like -- from those that came later and had time to make
their own calls, and ranks what is spreading fastest on the thinnest
confirmation first, because that is what burns a newsroom.

The gap below is a heuristic, not a finding, and the desk says so in
every row it produces. It cannot see a phone call, so an outlet that
genuinely confirmed a story in ten minutes is counted as same-moment.
That error is the safe direction: it asks for a check that was not
needed, rather than waving through one that was.
"""

import datetime
from typing import Optional

from src.models.database import Client, ClientType

DESK_LIMIT = 20

# How long after the first report an outlet has to publish before its
# story is treated as plausibly its own work rather than the same copy.
INDEPENDENT_GAP_MINUTES = 90

# Below this, a source's own record is too weak to carry a story alone.
WEAK_RELIABILITY = 0.55

# Enough separately-timed originals that the story stands up on its own.
CORROBORATION_SOURCES = 2

VERDICT_ORDER = {"confirm_first": 0, "check_attribution": 1, "safe_to_cite": 2}


def does_own_reporting(client: Client) -> bool:
    """Whether this client publishes their own work and carries the risk of it."""
    return client.client_type in (ClientType.JOURNALIST, ClientType.MEDIA_ANALYST)


def independently_carried(articles) -> bool:
    """True when some outlet carried this a clear gap after another.

    The one timing test, over stored articles. The product had three
    answers to "does this stand up": the citation pack marked a burst
    as same-moment, the party's evidence buckets did the same, and the
    claim matrix -- the one with the green pill on it -- counted
    distinct sources and called four outlets inside twenty minutes
    "source supported". Counting outlets is not the question; the
    question is whether anybody had time to check.
    """
    moments = sorted(
        (
            (
                article.published_at or article.fetched_at or article.ingested_at,
                article.source_id,
            )
            for article in articles
        ),
        key=lambda pair: pair[0] or datetime.datetime.min,
    )
    dated = [pair for pair in moments if pair[0]]
    if len(dated) < 2:
        return False
    gap = datetime.timedelta(minutes=INDEPENDENT_GAP_MINUTES)
    for (earlier, first_source), (later, second_source) in zip(dated, dated[1:]):
        if later - earlier > gap and first_source != second_source:
            return True
    return False


def _first_seen(stat: dict) -> Optional[datetime.datetime]:
    return stat.get("first_published_at") or stat.get("latest_published_at")


def _independent_sources(
    source_breakdown: list[dict],
    first_published_at: Optional[datetime.datetime],
) -> tuple[list[dict], list[dict]]:
    """Split originals into same-moment and later-than-the-gap.

    Aggregators are left out of both. They show a story travelling, which
    is worth knowing, but re-indexing someone else's page is not a second
    newsroom looking at the facts.
    """
    originals = [row for row in source_breakdown if row.get("source_type") != "aggregator"]
    if not first_published_at:
        return originals, []
    cutoff = first_published_at + datetime.timedelta(minutes=INDEPENDENT_GAP_MINUTES)
    same_moment = [row for row in originals if (_first_seen(row) or cutoff) < cutoff]
    later = [row for row in originals if (_first_seen(row) or cutoff) >= cutoff]
    return same_moment, later


def _verdict(
    same_moment: list[dict],
    later: list[dict],
    average_reliability: float,
) -> str:
    """What the journalist may do with this story right now."""
    originals = len(same_moment) + len(later)
    if originals <= 1:
        return "confirm_first"
    if not later:
        # Everyone published at once. That is one story reaching several
        # desks, not several desks checking it.
        return "check_attribution"
    if len(later) < CORROBORATION_SOURCES or average_reliability < WEAK_RELIABILITY:
        return "check_attribution"
    return "safe_to_cite"


def _why(
    verdict: str,
    same_moment: list[dict],
    later: list[dict],
    aggregators: int,
    average_reliability: float,
) -> str:
    """The reason, in the terms the decision was actually made on."""
    originator = (same_moment or later or [{}])[0].get("source_name") or "one outlet"
    originals = len(same_moment) + len(later)
    if verdict == "confirm_first":
        spread = f" It has already been picked up by {aggregators} aggregator(s)." if aggregators else ""
        return (
            f"Only {originator} is reporting this. Nothing here confirms it, "
            f"so repeating it means repeating them.{spread}"
        )
    if verdict == "safe_to_cite":
        followers = ", ".join(row.get("source_name") or "?" for row in later)
        return (
            f"{originator} reported this first and {followers} followed more than "
            f"{INDEPENDENT_GAP_MINUTES} minutes later, so more than one newsroom had "
            f"time to check it."
        )
    if not later:
        return (
            f"{originals} outlets carried this within {INDEPENDENT_GAP_MINUTES} minutes "
            f"of {originator}, which is what syndication looks like rather than "
            f"confirmation. Check whether any of them did their own reporting."
        )
    if average_reliability < WEAK_RELIABILITY:
        return (
            f"{len(later)} outlet(s) followed {originator} later, but the average "
            f"source record here is {round(average_reliability, 2)}. Weak outlets "
            f"agreeing with each other is not corroboration."
        )
    return (
        f"Only {len(later)} outlet(s) published late enough after {originator} to "
        f"have checked independently. One more would make this solid."
    )


def _what_to_check(verdict: str, same_moment: list[dict], later: list[dict]) -> str:
    originator = (same_moment or later or [{}])[0].get("source_name") or "the first outlet"
    if verdict == "confirm_first":
        return (
            f"Find a second outlet, a named source, or a document before using this. "
            f"If you cite it, attribute it to {originator} rather than stating it as fact."
        )
    if verdict == "check_attribution":
        return (
            f"Open the later reports and see whether they add a source of their own or "
            f"credit {originator}. If they credit {originator}, you still have one source."
        )
    return "Attribute the strongest two sources and keep the original URLs with the copy."


def _stories(count: int) -> str:
    """"1 story", not "1 stories". A desk built for people who write
    for a living should not open on a grammatical error."""
    return "1 story" if count == 1 else f"{count} stories"


def _headline(rows: list[dict], days: int) -> str:
    if not rows:
        return f"No matched stories in the last {days} days, so nothing to verify yet."
    unconfirmed = [row for row in rows if row["verdict"] == "confirm_first"]
    if unconfirmed:
        subject = (
            "The only matched story rests on a single outlet"
            if len(rows) == 1 else
            f"{len(unconfirmed)} of {_stories(len(rows))} rest on a single outlet"
        )
        return f"{subject}. Start with {unconfirmed[0]['title']}."
    attribution = [row for row in rows if row["verdict"] == "check_attribution"]
    if attribution:
        subject = (
            "the only matched story needs its attribution checked"
            if len(rows) == 1 else
            f"{len(attribution)} of {_stories(len(rows))} need their attribution checked"
        )
        return f"Nothing is single-source, but {subject} before use."
    if len(rows) == 1:
        return "The only matched story has independent corroboration."
    return f"All {len(rows)} matched stories have independent corroboration."


def build_verification_desk(
    clusters: list[dict],
    days: int,
) -> dict:
    """Rank a journalist's matched stories by how much trust they require.

    ``clusters`` are already-shaped story-cluster responses, so this reads
    the same source breakdown the stories page shows rather than counting
    sources a second way and disagreeing with it.
    """
    rows = []
    for cluster in clusters:
        breakdown = cluster.get("source_breakdown") or []
        first_published_at = cluster.get("first_published_at")
        same_moment, later = _independent_sources(breakdown, first_published_at)
        aggregators = cluster.get("aggregator_source_count") or 0
        average_reliability = cluster.get("average_reliability") or 0.0
        verdict = _verdict(same_moment, later, average_reliability)
        rows.append({
            "cluster_id": cluster.get("id"),
            "title": cluster.get("title"),
            "summary": cluster.get("summary"),
            "verdict": verdict,
            "why": _why(verdict, same_moment, later, aggregators, average_reliability),
            "what_to_check": _what_to_check(verdict, same_moment, later),
            "original_source_count": len(same_moment) + len(later),
            "same_moment_sources": [row.get("source_name") for row in same_moment],
            "independent_sources": [row.get("source_name") for row in later],
            "aggregator_source_count": aggregators,
            "average_reliability": round(average_reliability, 2),
            "article_count": cluster.get("article_count") or 0,
            "spread_hours": cluster.get("spread_hours"),
            "first_published_at": first_published_at,
            "last_published_at": cluster.get("last_published_at"),
        })

    # Weakest confirmation first, and within that the one travelling
    # furthest: a thin story that is already everywhere is the one most
    # likely to be repeated before anyone checks it.
    rows.sort(key=lambda row: (
        VERDICT_ORDER[row["verdict"]],
        -(row["article_count"] + row["aggregator_source_count"]),
        -(row["original_source_count"]),
    ))
    rows = rows[:DESK_LIMIT]

    return {
        "window_days": days,
        "stories_checked": len(rows),
        "needs_confirmation": sum(1 for row in rows if row["verdict"] == "confirm_first"),
        "needs_attribution_check": sum(1 for row in rows if row["verdict"] == "check_attribution"),
        "safe_to_cite": sum(1 for row in rows if row["verdict"] == "safe_to_cite"),
        "headline": _headline(rows, days),
        "note": (
            f"Independence is inferred from timing: an outlet that published more than "
            f"{INDEPENDENT_GAP_MINUTES} minutes after the first report had time to check. "
            f"That is a signal, not proof, and it cannot see a phone call. Read the "
            f"reports before relying on any row here."
        ),
        "stories": rows,
    }
