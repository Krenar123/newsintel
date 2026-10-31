"""Which of an agency's accounts needs attention today, and what to send.

A PR agency's whole job is triage: they look after a dozen names and need
to know, in the first minute of the day, which one has a problem. The
product gave them the same single-account workspace every other client
gets, so they had to open each name in turn and compare by eye.

The missing signal was movement. Severity alone ranks a long-running
story above one that broke an hour ago, which is backwards for this
reader -- a high-severity item they briefed the client on last week needs
less of their attention than a new one with two articles. So every
account is compared against the previous window of equal length, and the
ordering puts new and rising ahead of large and stale.

The update text is deliberately flat reporting: counts, outlets, and the
latest headline with its source. An agency sends these to their own
client under their own name, so the product states what happened and
leaves the judgement to them.
"""

import datetime
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from src.models.database import Client, ClientType, ClientWatchlistItem
from src.search.client_articles import articles_for_watchlist_item

DESK_LIMIT = 25

# How much a window has to grow or shrink before it is worth saying so.
RISING_MULTIPLE = 2
FADING_MULTIPLE = 2

MOVEMENT_ORDER = {"new": 0, "rising": 1, "steady": 2, "fading": 3}
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "none": 4}


def runs_an_agency_desk(client: Client) -> bool:
    """Whether this client watches other people's reputations rather than one."""
    return client.client_type == ClientType.PR_AGENCY


def _previous_window_count(
    db: Session,
    item: ClientWatchlistItem,
    since: datetime.datetime,
    days: int,
) -> int:
    """How many articles matched in the window immediately before this one.

    Asked for both windows at once and counted the older half here,
    this read the newest 100 rows and found none of them older than
    ``since`` for any account busy enough to fill them -- so the
    agency's loudest account was the one reported as "new, nothing in
    the window before". The query is bounded to the previous window.
    """
    start = since - datetime.timedelta(days=days)
    rows = articles_for_watchlist_item(db, item, start, limit=200, until=since)
    return len(rows)


def _movement(current: int, previous: int) -> tuple[str, str]:
    """Direction of travel, and a sentence saying it in counts."""
    if previous == 0:
        return "new", f"{current} new, nothing in the window before."
    if current >= previous * RISING_MULTIPLE:
        return "rising", f"{current}, up from {previous}."
    if current * FADING_MULTIPLE <= previous:
        return "fading", f"{current}, down from {previous}."
    return "steady", f"{current}, against {previous} before."


def _status(movement: str, severity: str, attack_count: int) -> str:
    """What the agency should do with this account this morning."""
    if attack_count and movement in ("new", "rising"):
        return "needs_attention"
    if severity in ("critical", "high") and movement != "fading":
        return "needs_attention"
    # Quiet has to mean quiet. A serious story that is dying down still gets
    # a glance, so only a low-severity fade earns it.
    if movement == "fading" and not attack_count and severity in ("low", "none"):
        return "quiet"
    return "monitor"


def _update_text(
    label: str,
    risk_item: dict,
    movement_note: str,
    days: int,
    latest_headline: Optional[str],
    latest_source: Optional[str],
) -> str:
    """A sourced paragraph the agency can paste into a client email."""
    window = "today" if days <= 1 else f"over the last {days} days"
    # This paragraph is pasted into client email under the agency's
    # own name, so "1 items across 1 outlets" is their typo, not ours.
    items = risk_item.get("article_count", 0)
    outlets = risk_item.get("source_count", 0)
    parts = [
        f"{label}: {items} {'item' if items == 1 else 'items'} {window} across "
        f"{outlets} {'outlet' if outlets == 1 else 'outlets'}. {movement_note}"
    ]
    attacks = risk_item.get("attack_count", 0)
    if attacks:
        categories = ", ".join(
            category.replace("_", " ")
            for category in (risk_item.get("attack_categories") or {})
        )
        parts.append(
            f"{attacks} of them carry attack language"
            + (f" ({categories})." if categories else ".")
        )
    if latest_headline:
        parts.append(f"Most recent: {latest_headline}"
                     + (f" ({latest_source})." if latest_source else "."))
    # Only where there is something to reply to. This sentence closed
    # every account's update, including a brewery changing its bottle
    # supplier, and the agency pastes these into client email.
    if attacks or risk_item.get("severity") in ("critical", "high"):
        parts.append("Open the response pack before replying publicly.")
    else:
        parts.append("Nothing here needs a reply; send as a monitoring note.")
    return " ".join(parts)


def build_agency_triage(
    db: Session,
    watchlist: Iterable[ClientWatchlistItem],
    risk_items: list[dict],
    since: datetime.datetime,
    days: int,
) -> dict:
    """Rank an agency's accounts by what needs them today."""
    by_label = {item.label: item for item in watchlist}
    desks = []

    for risk_item in risk_items:
        item = by_label.get(risk_item.get("label"))
        if item is None:
            continue
        current = risk_item.get("article_count", 0)
        previous = _previous_window_count(db, item, since, days)
        movement, movement_note = _movement(current, previous)
        severity = risk_item.get("severity", "none")
        attack_count = risk_item.get("attack_count", 0)

        # The newest matched story, from the risk item itself. Read
        # out of the attack list, this was blank for every account
        # with nothing hostile said about it -- which is most of an
        # agency's book, and the headline is the part the client
        # actually reads.
        latest_headline = risk_item.get("latest_title")
        latest_source = risk_item.get("latest_source")
        desks.append({
            "watchlist_item_id": item.id,
            "label": item.label,
            "status": _status(movement, severity, attack_count),
            "movement": movement,
            "movement_note": movement_note,
            "severity": severity,
            "article_count": current,
            "previous_article_count": previous,
            "source_count": risk_item.get("source_count", 0),
            "attack_count": attack_count,
            "latest_headline": latest_headline,
            "latest_source": latest_source,
            "what_to_send": _update_text(
                label=item.label,
                risk_item=risk_item,
                movement_note=movement_note,
                days=days,
                latest_headline=latest_headline,
                latest_source=latest_source,
            ),
        })

    # New and rising first, then severity, then volume. An account that broke
    # this morning outranks one the agency has been briefing on all week.
    desks.sort(key=lambda desk: (
        0 if desk["status"] == "needs_attention" else 1,
        MOVEMENT_ORDER.get(desk["movement"], 9),
        SEVERITY_ORDER.get(desk["severity"], 9),
        -desk["article_count"],
    ))
    desks = desks[:DESK_LIMIT]

    needs_attention = [desk for desk in desks if desk["status"] == "needs_attention"]
    quiet_count = sum(1 for desk in desks if desk["status"] == "quiet")

    return {
        "window_days": days,
        "accounts_tracked": len(by_label),
        "accounts_with_coverage": len(desks),
        "needs_attention": len(needs_attention),
        "headline": _headline(needs_attention, desks, days),
        "desks": desks,
        "note": (
            f"Movement compares this window against the {days} "
            f"{'day' if days == 1 else 'days'} before it. Accounts with no matched "
            "coverage in either window are not listed."
        ),
    }


def _headline(needs_attention: list[dict], desks: list[dict], days: int) -> str:
    window = "today" if days <= 1 else f"in the last {days} days"
    if not desks:
        return f"No matched coverage for any account {window}."
    if not needs_attention:
        return f"{len(desks)} accounts with coverage {window}, none needing a response."
    first = needs_attention[0]
    if len(needs_attention) == 1:
        return f"{first['label']} needs attention {window}."
    return (
        f"{len(needs_attention)} accounts need attention {window}, "
        f"starting with {first['label']}."
    )
