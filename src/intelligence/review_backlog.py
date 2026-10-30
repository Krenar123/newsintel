"""How much unchecked machine judgement a client is currently being shown.

Attack detection is generous on purpose. Missing a real attack costs a
client more than seeing one extra story, so a detection reaches their
dashboard as soon as it is made and a person confirms or rejects it
afterwards. The review queue is what makes that trade honest.

Nothing was applying any pressure to it. The queue was not in the
intelligence QA score, not in the operator fix queue, and not counted
anywhere else: it sat on one admin panel that someone had to think to
open. A pilot could run for weeks telling a political figure they were
under attack on the strength of a guess nobody had looked at.

The count alone is the wrong signal. A detection the model was 95% sure
about is probably right and can wait; one it was 55% sure about is
probably wrong and is on a client's screen right now. So the backlog is
weighted by the opposite of confidence, and by how long the thing has
been sitting there, because every day unreviewed is a day it was shown.
"""

import datetime
from typing import Iterable, Optional

WORST_LIMIT = 10

# Below this the detector is guessing, and an unreviewed guess is the
# one most likely to be telling a client something untrue.
SHAKY_CONFIDENCE = 0.7

# A detection older than this has been on a dashboard for days.
STALE_REVIEW_DAYS = 3

# Enough unchecked guesses that the queue is not being worked.
BACKLOG_WARN = 10
BACKLOG_FAIL = 40


def _age_days(value: Optional[str], now: datetime.datetime) -> Optional[int]:
    if not value:
        return None
    try:
        seen = datetime.datetime.fromisoformat(str(value).replace("Z", ""))
    except ValueError:
        return None
    return max(0, (now - seen).days)


def _headline(unreviewed: int, shaky: int, oldest: Optional[int], clients: int) -> str:
    if not unreviewed:
        return "Every detected attack has been reviewed."
    parts = [f"{unreviewed} detected attack(s) are being shown to {clients} client(s) unreviewed"]
    if shaky:
        parts.append(f"{shaky} of them below {int(SHAKY_CONFIDENCE * 100)}% confidence")
    if oldest and oldest >= STALE_REVIEW_DAYS:
        parts.append(f"the oldest for {oldest} days")
    return ", ".join(parts) + "."


def build_attack_review_backlog(
    candidates: Iterable[dict],
    now: datetime.datetime,
) -> dict:
    """Measure the unchecked half of the attack queue.

    ``candidates`` are the rows the admin review queue already builds,
    so this counts the same detections an operator would see rather than
    running detection a second way and disagreeing with it.
    """
    unreviewed = [
        row for row in candidates
        if (row.get("review_status") or "unreviewed") == "unreviewed"
    ]
    aged = [
        (row, _age_days(row.get("published_at"), now))
        for row in unreviewed
    ]
    ages = [age for _, age in aged if age is not None]
    oldest = max(ages) if ages else None
    shaky = [row for row in unreviewed if (row.get("confidence") or 0) < SHAKY_CONFIDENCE]
    clients = {row.get("client_id") for row in unreviewed if row.get("client_id")}

    if not unreviewed:
        status = "pass"
    elif (
        len(unreviewed) >= BACKLOG_FAIL
        or (oldest is not None and oldest >= STALE_REVIEW_DAYS and shaky)
    ):
        status = "fail"
    elif len(unreviewed) >= BACKLOG_WARN or shaky:
        status = "warn"
    else:
        status = "pass"

    # Shakiest first, then oldest: the detection most likely to be wrong
    # and longest on a client's screen is the one to open now.
    worst = sorted(
        aged,
        key=lambda pair: (pair[0].get("confidence") or 0, -(pair[1] or 0)),
    )[:WORST_LIMIT]

    return {
        "unreviewed": len(unreviewed),
        "shaky_unreviewed": len(shaky),
        "clients_affected": len(clients),
        "oldest_unreviewed_days": oldest,
        "status": status,
        "headline": _headline(len(unreviewed), len(shaky), oldest, len(clients)),
        "worst": [
            {
                "watchlist_item_id": row.get("watchlist_item_id"),
                "article_id": row.get("article_id"),
                "client_name": row.get("client_name"),
                "target": row.get("target") or row.get("watchlist_label"),
                "attacker": row.get("attacker"),
                "confidence": row.get("confidence"),
                "age_days": age,
                "title": row.get("title"),
                "url": row.get("url"),
                "source_name": row.get("source_name"),
            }
            for row, age in worst
        ],
        "note": (
            "Detection is deliberately generous, so an unreviewed item is a "
            "machine guess a client is already seeing as an attack. Confidence "
            "below "
            f"{int(SHAKY_CONFIDENCE * 100)}% is where it is most likely to be wrong."
        ),
    }
