# -*- coding: utf-8 -*-
"""How far back a brief looks on the first day of an account.

Section E of `docs/PRODUCT_DIRECTION.md`: "the first brief appears
immediately, because the corpus already holds the history. A new
client must never see an empty dashboard."

Measured on 29 November 2026 against a corpus holding twelve articles
about a watched politician across the previous twelve days: the
dashboard filled -- twelve matched articles, one risk row -- and the
daily brief said

    "Nova Partija: no new watchlist movement in this brief window"

because a daily brief covers a day, and the account was minutes old.
Nothing was broken. The brief was answering "what changed since
yesterday?" for somebody who has never had a yesterday here, and the
true answer to that question is nothing, which is also the least
useful sentence this product can produce on the morning somebody
starts paying for it.

So the first brief, and only the first, covers the history instead:
the plan's own history ceiling, capped, because a new reader wants
the last fortnight and not the last year. `period_days` on the
response says which window was used, and the summary is written from
the same number, so nothing claims to be a day that is not.
"""

from __future__ import annotations

import datetime
from typing import Optional

from sqlalchemy.orm import Session

from src.billing import entitlements
from src.clock import utc_now
from src.models.database import Client

#: The widest a catch-up brief goes, whatever history the plan allows.
#: Two weeks is enough to show somebody what their coverage looks like
#: and short enough that the first thing they read is still news.
FIRST_BRIEF_CAP_DAYS = 14

#: How long an account counts as new. One day, so the catch-up covers
#: both the screen they open on signing up and the 07:00 mail the next
#: morning, and is gone by the one after that.
NEW_ACCOUNT = datetime.timedelta(days=1)


def is_first_day(
    client: Client, *, now: Optional[datetime.datetime] = None,
) -> bool:
    created = getattr(client, "created_at", None)
    if created is None:
        return False
    return (now or utc_now()) - created < NEW_ACCOUNT


def window_days(
    db: Session,
    client: Client,
    *,
    default: int = 1,
    now: Optional[datetime.datetime] = None,
) -> int:
    """The number of days this client's brief should cover."""
    if not is_first_day(client, now=now):
        return default
    history = entitlements.ceiling(db, client, "history_days", default=default)
    if history is None:            # unlimited history, still capped here
        history = FIRST_BRIEF_CAP_DAYS
    return max(default, min(int(history), FIRST_BRIEF_CAP_DAYS))


__all__ = ["FIRST_BRIEF_CAP_DAYS", "NEW_ACCOUNT", "is_first_day", "window_days"]
