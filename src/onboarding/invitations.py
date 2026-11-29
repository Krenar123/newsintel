# -*- coding: utf-8 -*-
"""Becoming a client: the invitation, and what saying what you are grants.

`docs/PRODUCT_DIRECTION.md` section E asks for one path: sign up, say
what you are, pick what to watch, and see a first brief immediately.
Measured on 29 November 2026, none of its first three steps existed.
An operator created the account, the operator typed the watchlist, and
the client type was a card on the login screen that explained what the
user would see and granted nothing. The client's own token could not
add a single name to their own watchlist -- `403 Staff role required`.

Two decisions are worth stating, because both could reasonably have
gone the other way.

**The door is opened by an operator.** Not a public form. The build
order excludes self-serve card billing on purpose, and the reason
applies harder to the account itself: this product holds, for a
political figure, the list of everybody attacking them and drafts of
what they intend to say. A form that lets anybody open an account
naming themselves a party is a form that lets anybody open an account
naming themselves *somebody else's* party. So the operator invites an
address they have dealt with, and everything after that is the
client's own hands.

**What you are sets the shape, the plan sets the size.** Section E
says the client type sets default entitlements, and it must not mean
that typing "journalist" buys the journalist tier. A plan the operator
sold decides the ceilings; the type decides which features make sense
at all, and which trial comes with it. A journalist gets no response
assistant on any plan -- the same split that already refuses them
defence advice -- and a figure or party gets the three free response
drafts the pricing ladder names, as a `once` grant that does not
refill.
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import secrets
from typing import Optional, Sequence

from sqlalchemy.orm import Session

from src.billing import entitlements
from src.clock import utc_now
from src.models.database import (
    Client,
    ClientInvitation,
    ClientType,
    InvitationStatus,
    SubscriptionPlan,
)

#: How long an invitation is good for. Long enough to survive a weekend
#: and a holiday, short enough that a forwarded mail from last quarter
#: is not a live account.
DEFAULT_TTL = datetime.timedelta(days=14)

#: The types somebody may choose for themselves. `admin` is a staff
#: role wearing a client's clothes and is never offered.
SELECTABLE_TYPES: tuple[ClientType, ...] = (
    ClientType.POLITICAL_FIGURE,
    ClientType.POLITICAL_PARTY,
    ClientType.PR_AGENCY,
    ClientType.JOURNALIST,
    ClientType.MEDIA_ANALYST,
    ClientType.BUSINESS_RISK,
    ClientType.DIASPORA,
)


@dataclasses.dataclass(frozen=True)
class TypeDefaults:
    """What choosing this type starts the account with."""

    #: Used when the invitation names no plan. Never the expensive one:
    #: an unsold account should under-grant and be topped up, not
    #: over-grant and be clawed back.
    plan: SubscriptionPlan
    #: Switches forced off whatever the plan says, because the feature
    #: is not for this kind of client.
    withheld: tuple[str, ...] = ()
    #: `(feature, quantity, period)` granted on day one.
    trials: tuple[tuple[str, int, str], ...] = ()
    #: One sentence the sign-up screen shows beside the choice.
    blurb: str = ""


#: The response-draft trial the pricing ladder calls "three free
#: response drafts": `period="once"`, so it does not come back next
#: month the way a bundle allowance would.
_RESPONSE_TRIAL = (("response_draft", 3, "once"),)

#: Speaking-as features. A desk that researches other people has no
#: business drafting a statement in somebody's first person, and the
#: recommended-action split already refuses these personas the advice
#: that goes with it.
_SPEAKS_FOR_NOBODY = (
    "response_assistant", "campaign_war_room", "press_brief", "response_draft",
)

DEFAULTS: dict[ClientType, TypeDefaults] = {
    ClientType.POLITICAL_FIGURE: TypeDefaults(
        plan=SubscriptionPlan.BASIC,
        trials=_RESPONSE_TRIAL,
        blurb="Coverage of you, who is attacking you, and what to say back.",
    ),
    ClientType.POLITICAL_PARTY: TypeDefaults(
        plan=SubscriptionPlan.BASIC,
        trials=_RESPONSE_TRIAL,
        blurb="Coverage of the party, its people, and its opponents.",
    ),
    ClientType.PR_AGENCY: TypeDefaults(
        plan=SubscriptionPlan.BASIC,
        trials=_RESPONSE_TRIAL,
        blurb="One desk for several clients, with escalations and response work.",
    ),
    ClientType.JOURNALIST: TypeDefaults(
        plan=SubscriptionPlan.BASIC,
        withheld=_SPEAKS_FOR_NOBODY,
        blurb="Who else carried a story, which outlet was first, what is unverified.",
    ),
    ClientType.MEDIA_ANALYST: TypeDefaults(
        plan=SubscriptionPlan.BASIC,
        withheld=_SPEAKS_FOR_NOBODY,
        blurb="Narratives across outlets over time, not one story at a time.",
    ),
    ClientType.BUSINESS_RISK: TypeDefaults(
        plan=SubscriptionPlan.BASIC,
        withheld=("campaign_war_room",),
        blurb="Political and regulatory coverage that touches a company.",
    ),
    ClientType.DIASPORA: TypeDefaults(
        plan=SubscriptionPlan.FREE,
        withheld=_SPEAKS_FOR_NOBODY,
        blurb="The week in Macedonian politics, in plain language.",
    ),
}


def defaults_for(client_type: ClientType) -> TypeDefaults:
    try:
        return DEFAULTS[client_type]
    except KeyError:
        raise KeyError(
            f"No onboarding defaults for {client_type!r}. Add them to "
            "DEFAULTS, so a new client type cannot quietly inherit "
            "whatever the plan happens to include."
        ) from None


def selectable() -> list[dict]:
    """The choices the sign-up screen offers, with their blurbs."""
    return [
        {
            "value": client_type.value,
            "blurb": defaults_for(client_type).blurb,
            "withholds": list(defaults_for(client_type).withheld),
        }
        for client_type in SELECTABLE_TYPES
    ]


# ---------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------

def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def issue(
    db: Session,
    *,
    email: str,
    organisation_name: Optional[str] = None,
    plan: Optional[SubscriptionPlan] = None,
    country_code: str = "mk",
    language: str = "mk",
    invited_by: Optional[str] = None,
    note: Optional[str] = None,
    ttl: datetime.timedelta = DEFAULT_TTL,
    now: Optional[datetime.datetime] = None,
) -> tuple[ClientInvitation, str]:
    """Open the door. Returns the row and the token, which is not stored."""
    moment = now or utc_now()
    token = new_token()
    invitation = ClientInvitation(
        email=email.strip().lower(),
        organisation_name=(organisation_name or "").strip() or None,
        plan=plan,
        country_code=country_code,
        language=language,
        token_hash=hash_token(token),
        status=InvitationStatus.PENDING,
        invited_by=invited_by,
        note=note,
        created_at=moment,
        expires_at=moment + ttl,
    )
    db.add(invitation)
    return invitation, token


class InvitationProblem(Exception):
    """Why this token cannot be walked through, in words for the holder."""


def redeemable(
    db: Session, token: str, *, now: Optional[datetime.datetime] = None,
) -> ClientInvitation:
    """The invitation this token opens, or why it opens nothing.

    One sentence for every failure, because the holder of a bad token
    is either somebody whose invitation expired or somebody guessing,
    and telling the two apart is a favour only to the second.
    """
    moment = now or utc_now()
    invitation = (
        db.query(ClientInvitation)
        .filter(ClientInvitation.token_hash == hash_token(token or ""))
        .first()
    )
    if invitation is None:
        raise InvitationProblem("This invitation link is not valid.")
    if invitation.status is not InvitationStatus.PENDING:
        raise InvitationProblem("This invitation link is not valid.")
    if invitation.expires_at and invitation.expires_at <= moment:
        raise InvitationProblem("This invitation link is not valid.")
    return invitation


def apply_defaults(
    db: Session,
    client: Client,
    client_type: ClientType,
    *,
    granted_by: str = "onboarding",
    now: Optional[datetime.datetime] = None,
) -> list[str]:
    """Write the grants that saying what you are earns, and the denials.

    Returns the feature names touched, so the caller can show the
    person what their answer did rather than leaving it to be
    discovered later as an absence.
    """
    moment = now or utc_now()
    settings = defaults_for(client_type)
    touched: list[str] = []
    for feature in settings.withheld:
        entitlements.grant(
            db, client, feature, quantity=0, period="once",
            granted_by=granted_by, starts_at=moment,
            note=f"not offered to a {client_type.value} account",
        )
        touched.append(feature)
    bundle = entitlements.plan_bundle(client.plan)
    for feature, quantity, period in settings.trials:
        if feature in settings.withheld:
            continue
        # A grant replaces the plan's bundle rather than adding to it:
        # `allowance` ignores the bundle entirely once any active row
        # exists. So a three-draft trial written over a Defence plan
        # that already includes five would *take two away*. The trial
        # is a floor for accounts the plan gives less than it, not a
        # ceiling for accounts it gives more.
        included = bundle.get(feature, 0)
        if included == entitlements.UNLIMITED or included >= quantity:
            continue
        entitlements.grant(
            db, client, feature, quantity=quantity, period=period,
            granted_by=granted_by, starts_at=moment,
            note=f"included with a new {client_type.value} account",
        )
        touched.append(feature)
    return touched


def starting_plan(
    invitation: Optional[ClientInvitation], client_type: ClientType,
) -> SubscriptionPlan:
    """What the operator sold, or what the type gets when nothing was."""
    if invitation is not None and invitation.plan is not None:
        return invitation.plan
    return defaults_for(client_type).plan


__all__ = [
    "DEFAULTS", "DEFAULT_TTL", "InvitationProblem", "SELECTABLE_TYPES",
    "TypeDefaults", "apply_defaults", "defaults_for", "hash_token", "issue",
    "new_token", "redeemable", "selectable", "starting_plan",
]
