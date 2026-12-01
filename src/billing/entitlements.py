"""What a client is allowed to do, and how much of it is left.

This replaces a matrix of plan tiers. The matrix could say what a tier
included and nothing else, and the product being sold is not tiers: a
political figure costs an extra fifty euros a month to watch, a response
draft is free three times and paid after that, and a Facebook page is an
add-on somebody buys on its own. Those are grants against a client, not
rows in a tier table.

Four kinds of allowance were hiding behind the one matrix, and keeping
them apart is most of what this module is for:

``stock``
    A ceiling on rows that exist right now -- watchlist items, saved
    cases. Deleting one frees its slot, so usage is counted from the
    table being limited and never recorded. Metering it instead would
    charge a client for every item they had ever created.

``flow``
    Spent per use inside a window -- response drafts, press briefs.
    Three tries means three, and deleting the draft does not hand one
    back. Only these are written to ``feature_usage``.

``ceiling``
    A number that shapes behaviour and is never consumed -- days of
    history, turns in a conversation.

``switch``
    On or off.

The kind belongs to the feature, not to the grant, so a caller cannot
get it wrong by writing the grant differently.

Two rules worth stating because getting either wrong is silent:

A flow period is anchored on the grant, not on the calendar. Three a
month granted on the 28th refills on the 28th. Anchoring on the calendar
would give that client three uses in the last days of November and three
more on the 1st of December.

``check`` refuses and ``consume`` records, and they are deliberately two
calls. A caller runs ``check`` before the work and ``consume`` after it
succeeds, so a generation that failed on our side does not cost the
client one of their three. ``consume`` increments in the database rather
than reading, adding one and writing back, so two requests arriving
together cannot both spend the last one.
"""

from __future__ import annotations

import dataclasses
import datetime
import enum
from typing import Callable, Optional

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.clock import utc_now
from src.models.database import (
    Client,
    ClientEntitlement,
    ClientIncident,
    ClientWatchlistItem,
    FeatureUsage,
    FeatureUsageEvent,
    SubscriptionPlan,
    WatchlistItemType,
)

UNLIMITED = -1


class FeatureKind(str, enum.Enum):
    STOCK = "stock"
    FLOW = "flow"
    CEILING = "ceiling"
    SWITCH = "switch"


@dataclasses.dataclass(frozen=True)
class Feature:
    """One thing that can be granted, sold, or withheld."""

    name: str
    kind: FeatureKind
    label: str
    #: Stock only: how many of the thing this client has right now.
    count_rows: Optional[Callable[[Session, int], int]] = None


def _count_watchlist_items(db: Session, client_id: int) -> int:
    return (
        db.query(ClientWatchlistItem)
        .filter(ClientWatchlistItem.client_id == client_id)
        .count()
    )


def _count_facebook_pages(db: Session, client_id: int) -> int:
    return (
        db.query(ClientWatchlistItem)
        .filter(
            ClientWatchlistItem.client_id == client_id,
            ClientWatchlistItem.item_type == WatchlistItemType.FACEBOOK_PAGE,
        )
        .count()
    )


def _count_incidents(db: Session, client_id: int) -> int:
    return (
        db.query(ClientIncident)
        .filter(ClientIncident.client_id == client_id)
        .count()
    )


def _feature(name, kind, label, count_rows=None) -> Feature:
    return Feature(name=name, kind=kind, label=label, count_rows=count_rows)


FEATURES: dict[str, Feature] = {
    feature.name: feature
    for feature in (
        # Stock: counted from the rows they limit.
        _feature("watchlist_items", FeatureKind.STOCK,
                 "things you follow", _count_watchlist_items),
        _feature("facebook_pages", FeatureKind.STOCK,
                 "Facebook pages", _count_facebook_pages),
        _feature("incidents", FeatureKind.STOCK,
                 "saved cases", _count_incidents),
        # Ceilings: numbers that shape behaviour.
        _feature("history_days", FeatureKind.CEILING, "days of history"),
        _feature("chat_turns_per_conversation", FeatureKind.CEILING,
                 "turns in one conversation"),
        # Switches.
        _feature("alerts", FeatureKind.SWITCH, "alerts"),
        _feature("response_assistant", FeatureKind.SWITCH, "the response assistant"),
        _feature("evidence_archive", FeatureKind.SWITCH, "the evidence archive"),
        _feature("pdf_reports", FeatureKind.SWITCH, "PDF reports"),
        _feature("campaign_war_room", FeatureKind.SWITCH, "the campaign war room"),
        _feature("intelligence_chat", FeatureKind.SWITCH, "chat over your coverage"),
        # Flow: spent per use. These are what the add-on pricing sells.
        _feature("response_draft", FeatureKind.FLOW, "response drafts"),
        _feature("press_brief", FeatureKind.FLOW, "press-conference briefs"),
        _feature("chat_question", FeatureKind.FLOW, "chat questions"),
    )
}


def plan_bundle(plan: SubscriptionPlan) -> dict[str, int]:
    """What a plan grants a client holding no entitlement rows."""
    return dict(_PLAN_BUNDLES.get(plan, _PLAN_BUNDLES[SubscriptionPlan.BASIC]))


def feature_or_error(name: str) -> Feature:
    try:
        return FEATURES[name]
    except KeyError:
        raise KeyError(
            f"Unknown feature {name!r}. Add it to FEATURES with its kind, "
            "so callers cannot guess whether deleting the thing refunds it."
        ) from None


# ---------------------------------------------------------------------
# The starter bundle
# ---------------------------------------------------------------------

# What a plan grants a client who has no rows of their own. Every account
# created before entitlements existed is in exactly that position, so this
# table is the old matrix, kept so that nothing changes for them on the
# day this ships. New selling happens in grants, not here.
_PLAN_BUNDLES: dict[SubscriptionPlan, dict[str, int]] = {
    SubscriptionPlan.FREE: {
        "watchlist_items": 3, "facebook_pages": 0, "incidents": 3,
        "history_days": 7, "chat_turns_per_conversation": 0,
        "alerts": 0, "response_assistant": 0, "evidence_archive": 0,
        "pdf_reports": 0, "campaign_war_room": 0, "intelligence_chat": 0,
        "response_draft": 0, "press_brief": 0, "chat_question": 0,
    },
    SubscriptionPlan.BASIC: {
        "watchlist_items": 10, "facebook_pages": 2, "incidents": 25,
        "history_days": 30, "chat_turns_per_conversation": 10,
        "alerts": 1, "response_assistant": 0, "evidence_archive": 1,
        "pdf_reports": 0, "campaign_war_room": 0, "intelligence_chat": 1,
        "response_draft": 0, "press_brief": 0, "chat_question": UNLIMITED,
    },
    SubscriptionPlan.PRO: {
        "watchlist_items": 30, "facebook_pages": 10, "incidents": 100,
        "history_days": 90, "chat_turns_per_conversation": 50,
        "alerts": 1, "response_assistant": 1, "evidence_archive": 1,
        "pdf_reports": 1, "campaign_war_room": 0, "intelligence_chat": 1,
        "response_draft": 3, "press_brief": 0, "chat_question": UNLIMITED,
    },
    SubscriptionPlan.POLITICAL_DEFENSE: {
        "watchlist_items": 75, "facebook_pages": 25, "incidents": 300,
        "history_days": 365, "chat_turns_per_conversation": 100,
        "alerts": 1, "response_assistant": 1, "evidence_archive": 1,
        "pdf_reports": 1, "campaign_war_room": 1, "intelligence_chat": 1,
        "response_draft": 5, "press_brief": 1, "chat_question": UNLIMITED,
    },
    SubscriptionPlan.CAMPAIGN: {
        "watchlist_items": 200, "facebook_pages": 75, "incidents": 1000,
        "history_days": 730, "chat_turns_per_conversation": 200,
        "alerts": 1, "response_assistant": 1, "evidence_archive": 1,
        "pdf_reports": 1, "campaign_war_room": 1, "intelligence_chat": 1,
        "response_draft": 20, "press_brief": 8, "chat_question": UNLIMITED,
    },
    SubscriptionPlan.ENTERPRISE: {
        name: UNLIMITED for name in FEATURES
    },
}

# A flow allowance from the bundle refills monthly; the trial grants that
# do not are written as explicit `once` grants.
_BUNDLE_PERIOD = "monthly"


# ---------------------------------------------------------------------
# Periods
# ---------------------------------------------------------------------

_PERIOD_DAYS = {"daily": 1, "weekly": 7, "monthly": 30}


def _window_start(anchor: datetime.datetime, period: str, now: datetime.datetime):
    """The start of the window ``now`` falls in, counting from ``anchor``.

    Anchored on the grant rather than the calendar, so three a month
    granted on the 28th refills on the 28th.
    """
    if period == "once":
        return anchor
    days = _PERIOD_DAYS.get(period)
    if not days:
        return anchor
    length = datetime.timedelta(days=days)
    if now < anchor:
        return anchor
    elapsed = now - anchor
    return anchor + length * (elapsed // length)


def _naive(value: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
    """Compare against stored timestamps, which carry no timezone."""
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return value


# ---------------------------------------------------------------------
# Resolving an allowance
# ---------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Allowance:
    """What one client may do with one feature, right now."""

    feature: Feature
    quantity: int
    period: str
    anchor: datetime.datetime
    source: str  # "grant" or "plan"

    @property
    def is_unlimited(self) -> bool:
        return self.quantity == UNLIMITED

    @property
    def limit(self) -> Optional[int]:
        """The cap, or None when there is none. Never the usage."""
        return None if self.is_unlimited else self.quantity


def allowance(
    db: Session,
    client: Client,
    feature_name: str,
    *,
    now: Optional[datetime.datetime] = None,
) -> Allowance:
    """The best allowance this client holds for this feature.

    Grants are additive and the most generous active one wins, because a
    client on a plan plus an add-on holds two rows and the add-on is what
    they paid for. With no active grant, the plan's starter bundle
    applies, which is what every account created before this existed has.
    """
    feature = feature_or_error(feature_name)
    moment = _naive(now) or _naive(utc_now())

    rows = (
        db.query(ClientEntitlement)
        .filter(
            ClientEntitlement.client_id == client.id,
            ClientEntitlement.feature == feature_name,
        )
        .all()
    )
    active = [
        row for row in rows
        if (_naive(row.starts_at) or moment) <= moment
        and (row.ends_at is None or _naive(row.ends_at) > moment)
    ]
    if active:
        best = max(
            active,
            key=lambda row: (
                row.quantity == UNLIMITED,
                row.quantity,
                _naive(row.starts_at) or moment,
            ),
        )
        return Allowance(
            feature=feature,
            quantity=best.quantity,
            period=best.period or _BUNDLE_PERIOD,
            anchor=_naive(best.starts_at) or moment,
            source="grant",
        )

    bundle = _PLAN_BUNDLES.get(client.plan, _PLAN_BUNDLES[SubscriptionPlan.BASIC])
    return Allowance(
        feature=feature,
        quantity=bundle.get(feature_name, 0),
        period=_BUNDLE_PERIOD,
        anchor=_naive(client.created_at) or moment,
        source="plan",
    )


def period_window(
    db: Session,
    client: Client,
    feature_name: str,
    *,
    now: Optional[datetime.datetime] = None,
) -> tuple[datetime.datetime, Optional[datetime.datetime]]:
    """When the current window for a flow allowance started and ends."""
    moment = _naive(now) or _naive(utc_now())
    current = allowance(db, client, feature_name, now=moment)
    start = _window_start(current.anchor, current.period, moment)
    if current.period == "once":
        return start, None
    days = _PERIOD_DAYS.get(current.period)
    return start, (start + datetime.timedelta(days=days) if days else None)


# ---------------------------------------------------------------------
# Usage
# ---------------------------------------------------------------------


def usage_of(
    db: Session,
    client: Client,
    feature_name: str,
    *,
    now: Optional[datetime.datetime] = None,
) -> int:
    """How much of this feature the client has used.

    Stock is counted from the rows it limits so that deleting one frees
    its slot; flow is read from the meter for the current window.
    """
    feature = feature_or_error(feature_name)
    if feature.kind is FeatureKind.STOCK:
        return feature.count_rows(db, client.id)
    if feature.kind is not FeatureKind.FLOW:
        return 0
    start, _ = period_window(db, client, feature_name, now=now)
    row = (
        db.query(FeatureUsage)
        .populate_existing()
        .filter(
            FeatureUsage.client_id == client.id,
            FeatureUsage.feature == feature_name,
            FeatureUsage.period_start == start,
        )
        .first()
    )
    return int(row.used) if row else 0


def consume(
    db: Session,
    client: Client,
    feature_name: str,
    amount: int = 1,
    *,
    key: Optional[str] = None,
    now: Optional[datetime.datetime] = None,
) -> Optional[FeatureUsage]:
    """Record a use of a flow feature. Returns None for every other kind.

    Called *after* the work succeeded. A draft that failed to generate has
    not cost the client one of their three.

    ``key`` makes the spend idempotent. The response pack is produced by a
    model call behind a GET, and a client who clicks "Build response"
    twice on the same item has not asked for two drafts; pass the thing
    being drafted plus the day and the second call charges nothing.

    The counter is incremented by the database, not read into Python and
    written back, so two requests arriving together cannot both spend the
    last one.
    """
    feature = feature_or_error(feature_name)
    if feature.kind is not FeatureKind.FLOW:
        return None

    start, _ = period_window(db, client, feature_name, now=now)

    if key is not None:
        # A savepoint, not the session's transaction. A bare rollback
        # here would discard the caller's uncommitted work as well --
        # including an earlier, legitimate charge in the same request --
        # so a duplicate click would undo the draft it duplicated.
        try:
            with db.begin_nested():
                db.add(FeatureUsageEvent(
                    client_id=client.id,
                    feature=feature_name,
                    period_start=start,
                    idempotency_key=key,
                ))
        except IntegrityError:
            # Already charged for this exact thing. Nothing to add.
            return _usage_row(db, client, feature_name, start)

    table = FeatureUsage.__table__
    result = db.execute(
        update(table)
        .where(
            table.c.client_id == client.id,
            table.c.feature == feature_name,
            table.c.period_start == start,
        )
        .values(used=table.c.used + amount)
    )
    if result.rowcount == 0:
        try:
            with db.begin_nested():
                db.add(FeatureUsage(
                    client_id=client.id,
                    feature=feature_name,
                    period_start=start,
                    used=amount,
                ))
        except IntegrityError:
            # Another request opened the window between the update and
            # the insert. Theirs stands; add to it.
            db.execute(
                update(table)
                .where(
                    table.c.client_id == client.id,
                    table.c.feature == feature_name,
                    table.c.period_start == start,
                )
                .values(used=table.c.used + amount)
            )

    return _usage_row(db, client, feature_name, start)


def _usage_row(db: Session, client: Client, feature_name: str, start):
    """Read the counter back from the row, not from the session's copy.

    populate_existing, because the increment above goes straight to the
    database and the identity map still holds the row as it was. Without
    it a second consume in one session reads back the count it had before
    its own increment.
    """
    return (
        db.query(FeatureUsage)
        .populate_existing()
        .filter(
            FeatureUsage.client_id == client.id,
            FeatureUsage.feature == feature_name,
            FeatureUsage.period_start == start,
        )
        .first()
    )


# ---------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------


def remaining(
    db: Session,
    client: Client,
    feature_name: str,
    *,
    now: Optional[datetime.datetime] = None,
) -> Optional[int]:
    """How many are left, or None when there is no cap."""
    current = allowance(db, client, feature_name, now=now)
    if current.is_unlimited:
        return None
    return max(current.quantity - usage_of(db, client, feature_name, now=now), 0)


def at_limit_message(
    feature: "Feature",
    used: int,
    limit: int,
    resets_at: Optional[str] = None,
) -> str:
    """The sentence a client reads at the moment they are stopped.

    Its own function because it is the only part of a refusal a
    person actually reads, and because it has to be true of every
    feature that shares it. It was written for the watchlist --
    "You are following {used} {label}" -- and then inherited by every
    stock feature, so it rendered "You are following 7 things you
    follow" and "You are following 7 saved cases": a stutter and a
    wrong verb. "You have" is true of all of them.

    "Remove one, or add more" was ambiguous in the same breath as a
    refusal to add: more of the thing, or more allowance? It says who
    to ask.
    """
    if feature.kind is FeatureKind.STOCK:
        return (
            f"You have {used} {feature.label}, which is all your plan "
            "includes. Remove one, or ask us to raise the limit."
        )
    if resets_at:
        return (
            f"You have used all {limit} of your {feature.label} "
            "for this period."
        )
    return f"You have used all {limit} of your {feature.label}."


def check(
    db: Session,
    client: Client,
    feature_name: str,
    *,
    now: Optional[datetime.datetime] = None,
) -> None:
    """Refuse with 402 when the client may not do this. Records nothing.

    The detail is a dict rather than a sentence because the client's
    screen has to show what is left and when it returns, and parsing that
    back out of prose is how a number ends up wrong.
    """
    feature = feature_or_error(feature_name)
    current = allowance(db, client, feature_name, now=now)
    if current.is_unlimited:
        return

    if feature.kind is FeatureKind.SWITCH:
        if current.quantity > 0:
            return
        raise HTTPException(status_code=402, detail={
            "feature": feature_name,
            "kind": feature.kind.value,
            "message": f"Your plan does not include {feature.label}.",
            "used": None,
            "limit": None,
            "remaining": 0,
            "resets_at": None,
        })

    if feature.kind is FeatureKind.CEILING:
        return

    used = usage_of(db, client, feature_name, now=now)
    if used < current.quantity:
        return

    resets_at = None
    if feature.kind is FeatureKind.FLOW:
        _, end = period_window(db, client, feature_name, now=now)
        resets_at = end.isoformat() if end else None

    message = at_limit_message(feature, used, current.quantity, resets_at)

    raise HTTPException(status_code=402, detail={
        "feature": feature_name,
        "kind": feature.kind.value,
        "message": message,
        "used": used,
        "limit": current.quantity,
        "remaining": 0,
        "resets_at": resets_at,
    })


def ceiling(
    db: Session,
    client: Client,
    feature_name: str,
    default: Optional[int] = None,
) -> Optional[int]:
    """A ceiling's number, or None when it is unlimited."""
    current = allowance(db, client, feature_name)
    if current.is_unlimited:
        return None
    if current.quantity == 0 and default is not None:
        return default
    return current.quantity


# ---------------------------------------------------------------------
# Granting, and reporting
# ---------------------------------------------------------------------


def grant(
    db: Session,
    client: Client,
    feature_name: str,
    *,
    quantity: int,
    period: str = "monthly",
    starts_at: Optional[datetime.datetime] = None,
    ends_at: Optional[datetime.datetime] = None,
    granted_by: Optional[str] = None,
    note: Optional[str] = None,
) -> ClientEntitlement:
    """Give a client a feature. The caller commits."""
    feature_or_error(feature_name)
    if period not in {"once", "daily", "weekly", "monthly"}:
        raise ValueError(f"Unknown period {period!r}")
    row = ClientEntitlement(
        client_id=client.id,
        feature=feature_name,
        quantity=quantity,
        period=period,
        starts_at=_naive(starts_at) or _naive(utc_now()),
        ends_at=_naive(ends_at),
        granted_by=granted_by,
        note=note,
    )
    db.add(row)
    db.flush()
    return row


def entitlement_report(
    db: Session,
    client: Client,
    *,
    now: Optional[datetime.datetime] = None,
) -> dict:
    """Every feature, what it allows, and how much is left.

    ``limit`` is the cap and ``used`` is the count; an unlimited feature
    reports None for both the cap and what remains, rather than a number
    that would read as a limit. This codebase has shipped a cap rendered
    as a count more than once, and keeping them in separate keys with
    separate names is the cheapest way not to do it again.
    """
    report = {}
    for name, feature in FEATURES.items():
        current = allowance(db, client, name, now=now)
        used = usage_of(db, client, name, now=now)
        entry = {
            "kind": feature.kind.value,
            "label": feature.label,
            "source": current.source,
            "unlimited": current.is_unlimited,
            "limit": current.limit,
            "used": used,
            "remaining": remaining(db, client, name, now=now),
        }
        if feature.kind is FeatureKind.FLOW:
            start, end = period_window(db, client, name, now=now)
            entry["period"] = current.period
            entry["period_start"] = start.isoformat()
            entry["resets_at"] = end.isoformat() if end else None
        if feature.kind is FeatureKind.SWITCH:
            entry["enabled"] = current.is_unlimited or current.quantity > 0
            entry["used"] = None
            entry["remaining"] = None
        if feature.kind is FeatureKind.CEILING:
            entry["used"] = None
            entry["remaining"] = None
        report[name] = entry
    return report
