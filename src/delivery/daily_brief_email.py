# -*- coding: utf-8 -*-
"""The 07:00 brief, sent to the account it is about.

In Macedonian politics the person who has to react at 07:10 is reading
their phone, not a dashboard. The product has had a job at 07:00 since
the scheduler was written, and what it sent was a country-wide PDF with
a body of three statistics -- Articles, Sources, Key Figures -- each of
them the literal integer ``0``, written into the template data by the
job itself, over an empty list of categories and an ``Unsubscribe`` link
pointing at ``#``. Measured on a database holding five overnight
articles naming the subscriber's own watchlist entry, the message that
went out mentioned none of them and announced three zeros.

This sends the brief the dashboard already composes, to the address on
the account, in the account's language chrome. One composer feeds both,
because a morning email and a morning screen that disagree are worse
than either alone.

Two decisions worth stating:

**A quiet night is still sent.** A monitoring product whose morning mail
simply fails to arrive is indistinguishable from a monitoring product
that died in the night, and the client cannot tell which from an empty
inbox. The brief goes out saying nothing happened, in as many words.

**It is not a mailing list.** The address is the one on the account and
the brief is part of what the account is for, so there is no
double-opt-in and no one-click token; an operator turns it off per
account and the footer says so. The headers still mark it automated, so
a mailbox provider files it as what it is.
"""

from __future__ import annotations

import dataclasses
import datetime
import html
from email.message import EmailMessage
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from config import settings
from src.clock import utc_now
from src.onboarding import first_brief
from src.delivery.brief_email import (
    CollectingTransport,
    MONTHS,
    Transport,
    _base_message,
    _identity_line,
    normalise_language,
    smtp_transport,
)
from src.models.database import Client

#: The account setting that turns this off. Absent means on: a client
#: who has given us their address for a monitoring product has asked
#: to be monitored, and the brief is the monitoring.
SETTING = "daily_brief_email"

CHROME = {
    "mk": {
        "overnight": "Преку ноќ",
        "nothing": "Нема ништо ново за вашата листа во последните 24 часа.",
        "coverage": "Покриеност",
        "actions": "Следни чекори",
        "risks": "Ризици",
        "why": "Го добивате ова затоа што е адресата на сметката {account} во NewsIntel.",
        "stop": "За да престане, кажете му на вашиот контакт во NewsIntel.",
        "sources_label": "извори",
    },
    "sq": {
        "overnight": "Gjatë natës",
        "nothing": "Asgjë e re për listën tuaj në 24 orët e fundit.",
        "coverage": "Mbulimi",
        "actions": "Hapat e radhës",
        "risks": "Rreziqet",
        "why": "E merrni këtë sepse është adresa e llogarisë {account} në NewsIntel.",
        "stop": "Për ta ndalur, njoftoni kontaktin tuaj në NewsIntel.",
        "sources_label": "burime",
    },
    "en": {
        "overnight": "Overnight",
        "nothing": "Nothing new about your list in the last 24 hours.",
        "coverage": "Coverage",
        "actions": "Next steps",
        "risks": "Risks",
        "why": "You are receiving this because it is the address on the {account} account in NewsIntel.",
        "stop": "To stop it, tell your NewsIntel contact.",
        "sources_label": "sources",
    },
}


def chrome(language: Optional[str]) -> dict[str, str]:
    return CHROME.get(normalise_language(language), CHROME["en"])


def wants_the_brief(client: Client) -> bool:
    """Whether this account should get one at all."""
    if not client.is_active or not (client.email or "").strip():
        return False
    value = (client.settings_json or {}).get(SETTING)
    # Only an explicit refusal counts. A missing key is a new account,
    # not a decision, and treating it as "off" would mean the feature
    # silently covers nobody who existed before it shipped.
    return value is not False


def recipients(db: Session, country_code: str = "mk") -> list[Client]:
    return [
        client
        for client in (
            db.query(Client)
            .filter(Client.country_code == country_code)
            .order_by(Client.id.asc())
            .all()
        )
        if wants_the_brief(client)
    ]


def _date_words(moment: datetime.datetime, language: str) -> str:
    months = MONTHS.get(normalise_language(language), MONTHS["en"])
    return f"{moment.day} {months[moment.month - 1]}"


def subject_for(brief, client: Client, *, now: Optional[datetime.datetime] = None) -> str:
    """The headline, dated.

    The headline is what decides whether this is opened at 07:10, so it
    leads; the date is there because a brief read at noon should say
    which morning it is about.
    """
    moment = now or utc_now()
    headline = (brief.headline or "").strip()
    stamp = _date_words(moment, client.language)
    return f"{stamp}: {headline}" if headline else stamp


def _article_lines(brief, limit: int = 6) -> list[tuple[str, str, str]]:
    """Title, outlet and link for each piece of overnight coverage.

    Six, because this is read on a phone before a meeting. The brief
    itself holds more and the dashboard shows all of it.
    """
    return [
        (article.title or "", article.source_name or "", article.url or "")
        for article in (brief.matched_articles or [])[:limit]
    ]


def _risk_label(item) -> str:
    """One line per risk, and nothing from inside the record.

    Risk items are plain dicts carrying the whole internal row --
    risk_score, attack_details, watchlist_item_id, mention counts. A
    first draft of this reached for `.label` as an attribute, missed on
    a dict, fell through to `str(item)` and put the entire structure in
    a client's inbox. The severity and the name are what a reader at
    07:10 needs; the rest is for the screen.
    """
    if isinstance(item, dict):
        name = item.get("label") or item.get("title") or ""
        severity = item.get("severity") or ""
        count = item.get("article_count")
        parts = [str(name).strip()]
        if severity:
            parts.append(f"({severity})")
        if count:
            parts.append(f"— {count}")
        return " ".join(part for part in parts if part).strip()
    return str(getattr(item, "label", None) or getattr(item, "title", None) or item)


def message_for(
    brief,
    client: Client,
    *,
    now: Optional[datetime.datetime] = None,
) -> EmailMessage:
    """One account's copy of its own morning brief."""
    words = chrome(client.language)
    message = _base_message(client.email, subject_for(brief, client, now=now))
    message["List-ID"] = f"NewsIntel daily brief <daily.{client.country_code}.newsintel>"

    articles = _article_lines(brief)
    risks = [_risk_label(item) for item in (brief.risk_items or [])][:3]
    actions = [str(action) for action in (brief.recommended_actions or [])][:3]

    body = [words["overnight"], ""]
    if brief.headline:
        body.append(brief.headline)
    if brief.summary:
        body.append(brief.summary)
    if not articles and not risks:
        body.append(words["nothing"])
    body.append("")

    if risks:
        body.append(f"{words['risks']}:")
        for label in risks:
            body.append(f"  - {label}")
        body.append("")

    if articles:
        body.append(f"{words['coverage']}:")
        for title, source, url in articles:
            body.append(f"  - {title} — {source}")
            if url:
                body.append(f"    {url}")
        body.append("")

    if actions:
        body.append(f"{words['actions']}:")
        for action in actions:
            body.append(f"  - {action}")
        body.append("")

    body.append(words["why"].format(account=client.name))
    body.append(words["stop"])
    identity = _identity_line()
    if identity:
        body.append(identity)
    message.set_content("\n".join(body) + "\n")

    def esc(value: str) -> str:
        return html.escape(value or "")

    parts = [
        "<!doctype html><html><head><meta charset=\"utf-8\"></head>"
        "<body style=\"font-family:-apple-system,BlinkMacSystemFont,"
        "'Segoe UI',sans-serif;font-size:15px;line-height:1.55;"
        "color:#1c1917;max-width:34rem\">",
        f"<p style=\"font-size:12px;letter-spacing:.08em;text-transform:uppercase;"
        f"color:#78716c;margin:0 0 .5rem\">{esc(words['overnight'])}</p>",
    ]
    if brief.headline:
        parts.append(f"<h1 style=\"font-size:19px;margin:0 0 .6rem\">{esc(brief.headline)}</h1>")
    if brief.summary:
        parts.append(f"<p>{esc(brief.summary)}</p>")
    if not articles and not risks:
        parts.append(f"<p>{esc(words['nothing'])}</p>")
    if risks:
        parts.append(f"<h2 style=\"font-size:15px;margin:1.4rem 0 .4rem\">{esc(words['risks'])}</h2><ul>")
        for label in risks:
            parts.append(f"<li>{esc(label)}</li>")
        parts.append("</ul>")
    if articles:
        parts.append(f"<h2 style=\"font-size:15px;margin:1.4rem 0 .4rem\">{esc(words['coverage'])}</h2><ul>")
        for title, source, url in articles:
            link = (
                f"<a href=\"{html.escape(url, quote=True)}\">{esc(title)}</a>"
                if url else esc(title)
            )
            parts.append(
                f"<li>{link}<br><span style=\"font-size:13px;color:#78716c\">{esc(source)}</span></li>"
            )
        parts.append("</ul>")
    if actions:
        parts.append(f"<h2 style=\"font-size:15px;margin:1.4rem 0 .4rem\">{esc(words['actions'])}</h2><ul>")
        for action in actions:
            parts.append(f"<li>{esc(action)}</li>")
        parts.append("</ul>")
    parts.append(
        f"<p style=\"font-size:12px;color:#78716c;margin-top:2rem\">"
        f"{esc(words['why'].format(account=client.name))}<br>{esc(words['stop'])}"
        + (f"<br>{esc(identity)}" if identity else "")
        + "</p></body></html>"
    )
    message.add_alternative("".join(parts), subtype="html")
    return message


@dataclasses.dataclass
class SendReport:
    country_code: str
    considered: int = 0
    sent: int = 0
    failed: int = 0
    skipped_no_address: int = 0
    skipped_opted_out: int = 0
    errors: list[str] = dataclasses.field(default_factory=list)

    def as_dict(self) -> dict:
        return dataclasses.asdict(self)


def send_daily_briefs(
    db: Session,
    *,
    country_code: str = "mk",
    transport: Optional[Transport] = None,
    compose=None,
    now: Optional[datetime.datetime] = None,
    clients: Optional[Iterable[Client]] = None,
) -> SendReport:
    """Compose and send one brief per account that wants one.

    `compose` is injected rather than imported at module scope: the
    composer lives beside the endpoint in the API module, and importing
    that here at import time would make a delivery module depend on the
    whole application starting up.
    """
    if compose is None:
        from src.api.main import compose_client_daily_brief as compose

    report = SendReport(country_code=country_code)
    every = (
        list(clients)
        if clients is not None
        else db.query(Client).filter(Client.country_code == country_code)
            .order_by(Client.id.asc()).all()
    )
    wanted = []
    for client in every:
        if not client.is_active:
            continue
        if not (client.email or "").strip():
            report.skipped_no_address += 1
            continue
        if (client.settings_json or {}).get(SETTING) is False:
            report.skipped_opted_out += 1
            continue
        wanted.append(client)

    report.considered = len(wanted)
    if not wanted:
        return report

    own_transport = transport is None
    transport = transport or smtp_transport()
    try:
        for client in wanted:
            try:
                # The same window the screen would use, so an
                # account on its first morning is not mailed
                # "nothing changed" about a yesterday it did not
                # have. See src.onboarding.first_brief.
                window = first_brief.window_days(db, client, now=now)
                brief = compose(db, client, days=window)
                transport.send(message_for(brief, client, now=now))
                report.sent += 1
            except Exception as error:  # one bad account must not stop the round
                report.failed += 1
                report.errors.append(f"client {client.id}: {error}")
    finally:
        if own_transport:
            transport.close()
    return report


__all__ = [
    "CollectingTransport",
    "SETTING",
    "SendReport",
    "chrome",
    "message_for",
    "recipients",
    "send_daily_briefs",
    "subject_for",
    "wants_the_brief",
]
