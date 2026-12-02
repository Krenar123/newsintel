"""The free weekly brief, in somebody's inbox.

The brief has been written and published since 27 November; what was
missing was the half that makes it a newsletter. docs/PRODUCT_DIRECTION
section 5 is blunt about why it matters: a weekly "what happened, with
sources" that a reader can forward is the cheapest way this product
gets its next client, and nobody forwards a web page they have to
remember to visit.

Three things shape this module, and all three are about the recipient
rather than about us.

**Nothing is sent to an address that has not answered.** Anybody can
type anybody's address into a public form. A single opt-in list is
therefore not a list of people who asked for mail, it is a list of
addresses somebody typed, and the difference shows up the first time a
journalist gets a political newsletter they never requested. So:
subscribing creates a PENDING row and sends exactly one message, the
confirmation. The click on that link is the consent, and it is what
gets recorded. An address that never clicks is deleted, because an
unconfirmed address is personal data with nothing behind it.

**Every message can be left in one click, without us.** Each
subscriber carries their own unsubscribe token, so the link in your
copy is yours and unsubscribing never needs an account, a reply, or a
reason. The List-Unsubscribe and List-Unsubscribe-Post headers put the
same action in the mail client's own chrome, which is where most
people look for it and what the large mailbox providers have required
of bulk senders since 2024.

**A failure half way through the list does not mail the first half
twice.** The send is keyed on which brief each address last received,
written as each message goes out, so re-running after an SMTP timeout
picks up where it stopped.

What is deliberately not here: bounce handling, which needs an inbound
route this product does not have, so a hard bounce is counted and
noted rather than acted on; and any kind of open or click tracking,
which would mean a tracking pixel and a redirect domain, and which
nothing in the product needs.
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import html
import secrets
import smtplib
import time
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Any, Iterable, Optional, Protocol
from urllib.parse import quote

import structlog
from sqlalchemy.orm import Session

from config import settings
from src.clock import utc_now
from src.models.database import (
    BriefSubscriber,
    BriefSubscriberStatus,
    SavedBriefing,
)

logger = structlog.get_logger()

LANGUAGES = ("mk", "sq", "en")
DEFAULT_LANGUAGE = "mk"

#: Kept verbatim on the subscriber row at the moment of consent, not
#: referenced by key. Changing the wording here must not rewrite what
#: somebody agreed to last year.
CONSENT_TEXT = {
    "mk": (
        "Се согласувам да ја примам бесплатната неделна резиме-анализа "
        "на NewsIntel на оваа адреса. Мојата адреса се чува само за "
        "испраќање на резимето и не се споделува со трети лица. Можам "
        "да се одјавам со еден клик во секоја порака."
    ),
    "sq": (
        "Pranoj ta marr përmbledhjen javore falas të NewsIntel në këtë "
        "adresë. Adresa ime ruhet vetëm për dërgimin e përmbledhjes dhe "
        "nuk u jepet palëve të treta. Mund të çregjistrohem me një klik "
        "në çdo mesazh."
    ),
    "en": (
        "I agree to receive NewsIntel's free weekly brief at this "
        "address. My address is kept only to send the brief and is not "
        "shared with anyone else. I can unsubscribe with one click in "
        "any message."
    ),
}

CHROME = {
    "mk": {
        "subject_confirm": "Потврдете ја претплатата на неделното резиме",
        "confirm_lead": (
            "Некој ја внесе оваа адреса за бесплатното неделно резиме на "
            "NewsIntel. Ако тоа бевте вие, потврдете со линкот подолу. "
            "Ако не бевте, не правете ништо — без потврда нема да "
            "добиете ниту една порака и адресата се брише."
        ),
        "confirm_action": "Потврдете ја претплатата",
        "confirmed": "Претплатата е потврдена. Првото резиме пристигнува во понеделник наутро.",
        "unsubscribed": "Отпишани сте. Нема да добиете повеќе пораки.",
        "already": "Оваа врска е веќе искористена или истече.",
        "names_heading": "Најчесто спомнувани",
        "sources_heading": "Извори",
        "unsubscribe": "Одјава",
        "why": "Ја добивате оваа порака затоа што ја потврдивте претплатата на",
        "read_online": "Прочитајте го на веб",
        "opening_ungrouped_one": "{articles} статија е собрана во {window} и сè уште не е групирана во приказна. Ништо подолу не недостига од неделата; групирањето не е извршено.",
        "opening_ungrouped_other": "{articles} статии се собрани во {window} и ниту една сè уште не е групирана во приказна. Ништо подолу не недостига од неделата; групирањето не е извршено.",
        "opening_nothing": "Нема зачувана покриеност за {window}. Ова е празнина во тоа што го собравме, а не мирна недела.",
        "opening_one": "{articles} статија е собрана во {window}. {stories} подолу, {multi} пренесени од повеќе од еден портал.",
        "opening_other": "{articles} статии се собрани во {window}. {stories} подолу, {multi} пренесени од повеќе од еден портал.",
        "stories_one": "{count} приказна",
        "stories_other": "{count} приказни",
        "spread_one": "Само еден портал го пренел ова засега, па третирајте го како непотврдено.",
        "spread_two": "Два портала го пренеле ова.",
        "spread_many": "{count} портали го пренеле ова.",
        "disclaimer": "Секој ред овде доаѓа од зачувана статија и го именува порталот што ја објавил. Приказна пренесена од само еден портал е означена како таква и не е потврдена од никој друг.",
    },
    "sq": {
        "subject_confirm": "Konfirmoni abonimin në përmbledhjen javore",
        "confirm_lead": (
            "Dikush e shkroi këtë adresë për përmbledhjen javore falas të "
            "NewsIntel. Nëse ishit ju, konfirmoni me lidhjen më poshtë. "
            "Nëse jo, mos bëni asgjë — pa konfirmim nuk merrni asnjë "
            "mesazh dhe adresa fshihet."
        ),
        "confirm_action": "Konfirmo abonimin",
        "confirmed": "Abonimi u konfirmua. Përmbledhja e parë vjen të hënën në mëngjes.",
        "unsubscribed": "U çregjistruat. Nuk do të merrni më mesazhe.",
        "already": "Kjo lidhje është përdorur tashmë ose ka skaduar.",
        "names_heading": "Më të përmendurit",
        "sources_heading": "Burimet",
        "unsubscribe": "Çregjistrohu",
        "why": "E merrni këtë mesazh sepse e konfirmuat abonimin më",
        "read_online": "Lexoje në internet",
        "opening_ungrouped_one": "{articles} artikull u mblodh në {window} dhe ende nuk është grupuar në një histori. Asgjë më poshtë nuk mungon nga java; grupimi nuk ka funksionuar.",
        "opening_ungrouped_other": "{articles} artikuj u mblodhën në {window} dhe asnjë prej tyre nuk është grupuar ende në një histori. Asgjë më poshtë nuk mungon nga java; grupimi nuk ka funksionuar.",
        "opening_nothing": "Nuk ka mbulim të ruajtur për {window}. Kjo është një mangësi në atë që mblodhëm, jo një javë e qetë.",
        "opening_one": "{articles} artikull u mblodh në {window}. {stories} më poshtë, {multi} të përcjella nga më shumë se një portal.",
        "opening_other": "{articles} artikuj u mblodhën në {window}. {stories} më poshtë, {multi} të përcjella nga më shumë se një portal.",
        "stories_one": "{count} histori",
        "stories_other": "{count} histori",
        "spread_one": "Vetëm një portal e ka përcjellë këtë deri tani, prandaj trajtojeni si të pakonfirmuar.",
        "spread_two": "Dy portale e kanë përcjellë këtë.",
        "spread_many": "{count} portale e kanë përcjellë këtë.",
        "disclaimer": "Çdo rresht këtu vjen nga një artikull i ruajtur dhe e emërton portalin që e botoi. Një histori e përcjellë nga një portal i vetëm është shënuar si e tillë dhe nuk është konfirmuar nga askush tjetër.",
    },
    "en": {
        "subject_confirm": "Confirm your weekly brief subscription",
        "confirm_lead": (
            "Somebody entered this address for NewsIntel's free weekly "
            "brief. If that was you, confirm with the link below. If it "
            "was not, do nothing — without a confirmation you will not "
            "receive a single message and the address is deleted."
        ),
        "confirm_action": "Confirm the subscription",
        "confirmed": "Subscription confirmed. The first brief arrives on Monday morning.",
        "unsubscribed": "You are unsubscribed. No further messages will be sent.",
        "already": "This link has already been used, or it expired.",
        "names_heading": "Most named",
        "sources_heading": "Sources",
        "unsubscribe": "Unsubscribe",
        "why": "You are receiving this because you confirmed a subscription on",
        "read_online": "Read it on the web",
        "opening_ungrouped_one": "{articles} article was collected in {window}, and it has not been grouped into a story yet. Nothing below is missing from the week; the grouping has not run.",
        "opening_ungrouped_other": "{articles} articles were collected in {window}, and none of them has been grouped into a story yet. Nothing below is missing from the week; the grouping has not run.",
        "opening_nothing": "No stored coverage for {window}. This is a gap in what we collected, not a quiet week.",
        "opening_one": "{articles} article was collected in {window}. {stories} below, {multi} of them carried by more than one outlet.",
        "opening_other": "{articles} articles were collected in {window}. {stories} below, {multi} of them carried by more than one outlet.",
        "stories_one": "{count} story",
        "stories_other": "{count} stories",
        "spread_one": "Only one outlet has reported this so far, so treat it as unconfirmed.",
        "spread_two": "Two outlets reported this.",
        "spread_many": "{count} outlets reported this.",
        "disclaimer": "Every line here comes from a stored article and names the outlet that published it. A story carried by one outlet is marked as such and has not been confirmed by anybody else.",
    },
}


#: Python's %B gives English whatever the locale environment says,
#: and a server's locale is not the reader's in any case. Same
#: reasoning as the weekday tables in frontend/src/i18n.ts: the date is
#: in the subject line, which is the one string every reader sees.
MONTHS = {
    "mk": [
        "јануари", "февруари", "март", "април", "мај", "јуни",
        "јули", "август", "септември", "октомври", "ноември", "декември",
    ],
    "sq": [
        "janar", "shkurt", "mars", "prill", "maj", "qershor",
        "korrik", "gusht", "shtator", "tetor", "nëntor", "dhjetor",
    ],
    "en": [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ],
}

COUNTRY_NAMES = {
    "mk": {
        "mk": "Северна Македонија",
        "sq": "Maqedonia e Veriut",
        "en": "North Macedonia",
    },
}

HEADLINES = {
    "mk": "{country}: неделата {window}",
    "sq": "{country}: java {window}",
    "en": "{country}: the week of {window}",
}


def chrome(language: str) -> dict[str, str]:
    return CHROME.get(normalise_language(language), CHROME[DEFAULT_LANGUAGE])


def normalise_language(language: Optional[str]) -> str:
    code = (language or DEFAULT_LANGUAGE).strip().lower()[:2]
    return code if code in LANGUAGES else DEFAULT_LANGUAGE


def normalise_email(email: str) -> str:
    """Lowercase and strip, and nothing cleverer.

    Not stripping dots or +tags: those are Gmail's rules, not the
    internet's, and treating `a.b@` and `ab@` as one address is wrong
    at most other providers.
    """
    return (email or "").strip().lower()


def looks_like_an_address(email: str) -> bool:
    """Enough to reject a typo, not an attempt to validate RFC 5322.

    The real check is that a human clicks the link we send, which no
    regular expression can do.
    """
    if not email or len(email) > 320 or " " in email:
        return False
    local, _, domain = email.partition("@")
    if not local or not domain or "." not in domain:
        return False
    return not domain.startswith(".") and not domain.endswith(".")


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ── Transports ────────────────────────────────────────────────────────

class Transport(Protocol):
    """Somewhere to hand a finished message.

    An interface rather than a direct smtplib call so that the tests,
    and `--dry-run`, exercise the real composition -- headers,
    per-recipient tokens, encoding -- without an SMTP server anywhere
    and without the chance of mailing a real person from a test.
    """

    def send(self, message: EmailMessage) -> None: ...

    def close(self) -> None: ...


class CollectingTransport:
    """Keeps the messages instead of sending them."""

    def __init__(self) -> None:
        self.messages: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> None:
        self.messages.append(message)

    def close(self) -> None:
        return None


class SmtpTransport:
    """One connection for the whole list.

    The report sender opens a connection per message, which is fine for
    a handful of clients and wrong for a mailing list: a shared SMTP
    account counts connections as well as messages, and the list stops
    half way through with no record of where.
    """

    def __init__(
        self,
        host: str,
        port: int,
        user: Optional[str],
        password: Optional[str],
        *,
        pause_seconds: float = 0.0,
    ) -> None:
        self._server = smtplib.SMTP(host, port, timeout=30)
        self._server.ehlo()
        self._server.starttls()
        self._server.ehlo()
        if user and password:
            self._server.login(user, password)
        self._pause = pause_seconds

    def send(self, message: EmailMessage) -> None:
        self._server.send_message(message)
        if self._pause:
            time.sleep(self._pause)

    def close(self) -> None:
        try:
            self._server.quit()
        except Exception:  # pragma: no cover - a closed socket is not news
            pass


def smtp_transport() -> SmtpTransport:
    return SmtpTransport(
        settings.smtp_host,
        settings.smtp_port,
        settings.smtp_user,
        settings.smtp_password,
        pause_seconds=settings.brief_email_pause_seconds,
    )


# ── The list ──────────────────────────────────────────────────────────

@dataclasses.dataclass
class SubscribeResult:
    """What happened, for the caller -- never for the response body.

    The public endpoint answers the same way whatever this says. If it
    did not, anybody could use the form to find out which addresses are
    on the list, which is a question about somebody's politics in a
    country where that is not an idle question.
    """

    subscriber: Optional[BriefSubscriber]
    confirm_token: Optional[str]
    outcome: str


def subscribe(
    db: Session,
    *,
    email: str,
    language: str = DEFAULT_LANGUAGE,
    country_code: str = "mk",
    ip: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> SubscribeResult:
    """Record the request and mint a confirmation token.

    Sends nothing: the caller sends, so that a failure to send is a
    failure of the request rather than a row that quietly waits for a
    message that never went out.
    """
    address = normalise_email(email)
    if not looks_like_an_address(address):
        return SubscribeResult(None, None, "invalid")

    language = normalise_language(language)
    existing = (
        db.query(BriefSubscriber)
        .filter(BriefSubscriber.email == address)
        .one_or_none()
    )

    if existing and existing.status == BriefSubscriberStatus.CONFIRMED:
        # Already on the list. Sending another confirmation would let
        # the form be used to mail a confirmed subscriber repeatedly.
        return SubscribeResult(existing, None, "already_confirmed")

    token = new_token()
    now = utc_now()
    if existing is None:
        existing = BriefSubscriber(email=address)
        db.add(existing)

    existing.language = language
    existing.country_code = (country_code or "mk").lower()
    existing.status = BriefSubscriberStatus.PENDING
    existing.confirm_token_hash = hash_token(token)
    existing.confirm_sent_at = now
    existing.consent_text = CONSENT_TEXT[language]
    existing.consent_ip = ip
    existing.consent_user_agent = (user_agent or "")[:512] or None
    # A previous unsubscribe is being undone by the person themselves,
    # so the old timestamps must not survive into the new consent.
    existing.unsubscribed_at = None
    existing.confirmed_at = None
    db.flush()
    return SubscribeResult(existing, token, "pending")


def confirm(db: Session, token: str) -> Optional[BriefSubscriber]:
    """Turn a pending row into a subscriber, once."""
    if not token:
        return None
    subscriber = (
        db.query(BriefSubscriber)
        .filter(BriefSubscriber.confirm_token_hash == hash_token(token))
        .one_or_none()
    )
    if subscriber is None or subscriber.status != BriefSubscriberStatus.PENDING:
        return None
    if _pending_has_expired(subscriber):
        return None

    subscriber.status = BriefSubscriberStatus.CONFIRMED
    subscriber.confirmed_at = utc_now()
    # Spent. The link in the mailbox must not work a second time.
    subscriber.confirm_token_hash = None
    subscriber.unsubscribe_token_hash = subscriber.unsubscribe_token_hash or hash_token(
        new_token()
    )
    return subscriber


def issue_unsubscribe_token(subscriber: BriefSubscriber) -> str:
    """A fresh token for this copy of this message.

    Minted at send time rather than stored once, so the link in an old
    message keeps working only as long as the row does, and a token
    that leaks out of one forwarded email unsubscribes that person --
    which is the worst it can do, and is the point.
    """
    token = new_token()
    subscriber.unsubscribe_token_hash = hash_token(token)
    return token


def unsubscribe(db: Session, token: str) -> Optional[BriefSubscriber]:
    if not token:
        return None
    subscriber = (
        db.query(BriefSubscriber)
        .filter(BriefSubscriber.unsubscribe_token_hash == hash_token(token))
        .one_or_none()
    )
    if subscriber is None:
        return None
    if subscriber.status != BriefSubscriberStatus.UNSUBSCRIBED:
        subscriber.status = BriefSubscriberStatus.UNSUBSCRIBED
        subscriber.unsubscribed_at = utc_now()
    # The row stays, so that a later form submission cannot be mailed
    # on the strength of the consent this just withdrew.
    return subscriber


def _pending_has_expired(subscriber: BriefSubscriber) -> bool:
    sent = subscriber.confirm_sent_at
    if sent is None:
        return True
    if sent.tzinfo is not None:
        # Every stored column here is a naive UTC DateTime and
        # src/clock.py keeps utc_now() naive to match. A caller that
        # handed us an aware value is converted rather than refused.
        sent = sent.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return utc_now() - sent > datetime.timedelta(
        hours=settings.brief_pending_expiry_hours
    )


def purge_expired_pending(db: Session) -> int:
    """Delete addresses that were never confirmed.

    Not housekeeping: an address somebody typed and nobody confirmed is
    personal data held with no basis at all, and the longer it sits the
    harder that is to defend.
    """
    cutoff = utc_now() - datetime.timedelta(hours=settings.brief_pending_expiry_hours)
    stale = (
        db.query(BriefSubscriber)
        .filter(
            BriefSubscriber.status == BriefSubscriberStatus.PENDING,
            BriefSubscriber.confirm_sent_at < cutoff,
        )
        .all()
    )
    for subscriber in stale:
        db.delete(subscriber)
    return len(stale)


def recipients(
    db: Session,
    *,
    country_code: str,
    briefing_id: int,
) -> list[BriefSubscriber]:
    """Confirmed addresses that have not had this brief already."""
    return (
        db.query(BriefSubscriber)
        .filter(
            BriefSubscriber.status == BriefSubscriberStatus.CONFIRMED,
            BriefSubscriber.country_code == (country_code or "mk").lower(),
            (BriefSubscriber.last_sent_briefing_id.is_(None))
            | (BriefSubscriber.last_sent_briefing_id != briefing_id),
        )
        .order_by(BriefSubscriber.id)
        .all()
    )


# ── The message ───────────────────────────────────────────────────────

def _safe_url(url: Optional[str]) -> Optional[str]:
    """Only http(s) survives into an href.

    Every URL in a brief came off somebody else's web page. A scraped
    `javascript:` or `data:` link rendered into an anchor is a script
    in the reader's mail client, and the mail clients that strip it are
    not the ones political staff use.
    """
    if not url:
        return None
    candidate = url.strip()
    lowered = candidate.lower()
    if lowered.startswith("http://") or lowered.startswith("https://"):
        return candidate
    return None


def link(base: str, path: str, token: str) -> str:
    return f"{base.rstrip('/')}{path}?token={quote(token, safe='')}"


def confirm_url(token: str, base: Optional[str] = None) -> str:
    return link(base or settings.public_base_url, "/api/v1/briefs/weekly/confirm", token)


def unsubscribe_url(token: str, base: Optional[str] = None) -> str:
    return link(base or settings.public_base_url, "/api/v1/briefs/weekly/unsubscribe", token)


def _from_header() -> str:
    address = settings.brief_email_from or settings.sender_email
    return formataddr(("NewsIntel", address))


def _base_message(to: str, subject: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = _from_header()
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid()
    if settings.brief_email_reply_to:
        message["Reply-To"] = settings.brief_email_reply_to
    # Mailing list, not a personal message. Mailbox providers file a
    # bulk message that says so far better than one that pretends.
    message["Auto-Submitted"] = "auto-generated"
    message["Precedence"] = "bulk"
    return message


def confirmation_message(
    subscriber: BriefSubscriber,
    token: str,
    *,
    base_url: Optional[str] = None,
) -> EmailMessage:
    """The only message a PENDING address ever receives."""
    words = chrome(subscriber.language)
    url = confirm_url(token, base_url)
    message = _base_message(subscriber.email, words["subject_confirm"])
    message.set_content(
        f"{words['confirm_lead']}\n\n"
        f"{words['confirm_action']}:\n{url}\n\n"
        f"{subscriber.consent_text or CONSENT_TEXT[normalise_language(subscriber.language)]}\n"
        f"{_identity_line()}\n"
    )
    message.add_alternative(
        "<!doctype html><html><head><meta charset=\"utf-8\"></head>"
        "<body style=\"font-family:-apple-system,"
        "BlinkMacSystemFont,'Segoe UI',sans-serif;font-size:15px;"
        "line-height:1.55;color:#1c1917;max-width:34rem\">"
        f"<p>{html.escape(words['confirm_lead'])}</p>"
        f"<p><a href=\"{html.escape(url, quote=True)}\">"
        f"{html.escape(words['confirm_action'])}</a></p>"
        f"<p style=\"font-size:13px;color:#57534e\">"
        f"{html.escape(subscriber.consent_text or '')}</p>"
        f"<p style=\"font-size:12px;color:#78716c\">{html.escape(_identity_line())}</p>"
        "</body></html>",
        subtype="html",
    )
    return message


def _identity_line() -> str:
    """Who is sending this.

    A commercial message has to identify its sender, and "NewsIntel" is
    a product name rather than an identification. Left empty until the
    owner fills it in; the send refuses to run without it rather than
    going out anonymously.
    """
    return settings.brief_email_sender_identity or ""


def brief_message(
    subscriber: BriefSubscriber,
    stored: SavedBriefing,
    unsubscribe: str,
    *,
    base_url: Optional[str] = None,
) -> EmailMessage:
    """One reader's copy, with their own unsubscribe link in it."""
    payload = dict(stored.payload or {})
    words = chrome(subscriber.language)
    url = unsubscribe_url(unsubscribe, base_url)
    subject = headline(payload, stored, subscriber.language)

    message = _base_message(subscriber.email, subject)
    # The mail client's own unsubscribe button, which is where most
    # people look. One-click, so it does not land on a page that asks
    # them to confirm that they meant it.
    message["List-Unsubscribe"] = f"<{url}>"
    message["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    message["List-ID"] = f"NewsIntel weekly brief <brief.{stored.country_code}.newsintel>"

    message.set_content(_plain_body(payload, words, url, subscriber, subject))
    message.add_alternative(
        _html_body(payload, words, url, subscriber, subject), subtype="html"
    )
    return message


def _footer_lines(words: dict[str, str], subscriber: BriefSubscriber) -> list[str]:
    confirmed = subscriber.confirmed_at
    when = confirmed.strftime("%d.%m.%Y") if confirmed else "?"
    lines = [f"{words['why']} {when}."]
    identity = _identity_line()
    if identity:
        lines.append(identity)
    return lines


def plural_category(language: str, count: int) -> str:
    """"one" or "other", by the language's own rule.

    Macedonian is not English here: 21 статија takes the singular form
    and 5 статии does not, so counting `== 1` prints the wrong noun
    four times in ten. The frontend asks Intl.PluralRules for this;
    the server has no ICU, so the two rules that matter are written
    out. Albanian and English agree on `== 1`.
    """
    language = normalise_language(language)
    if language == "mk":
        return "one" if count % 10 == 1 and count % 100 != 11 else "other"
    return "one" if count == 1 else "other"


def _plural(words: dict[str, str], stem: str, language: str, count: int) -> str:
    key = f"{stem}_{plural_category(language, count)}"
    return words[key].format(count=count)


def spread_sentence(payload_story: dict[str, Any], words: dict[str, str]) -> str:
    """How widely a story travelled, in the reader's language.

    The stored brief holds this sentence in English, because it is
    composed once a week and read by everybody. Rebuilt here from
    `source_count`, which is a number and travels: a Macedonian
    newsletter whose every headline is Macedonian and whose every
    second line is "4 outlets reported this" reads like a translation
    somebody abandoned.
    """
    count = payload_story.get("source_count")
    if not isinstance(count, int):
        return str(payload_story.get("spread") or "")
    if count >= 3:
        return words["spread_many"].format(count=count)
    if count == 2:
        return words["spread_two"]
    return words["spread_one"]


def opening_sentence(payload: dict[str, Any], words: dict[str, str], language: str) -> str:
    stories = payload.get("stories") or []
    articles = payload.get("article_count")
    window = window_label(payload, language) or payload.get("window_label") or ""
    if not isinstance(articles, int):
        return str(payload.get("opening") or "")
    if not stories:
        # The two silences, and they are different problems: no
        # articles at all is a collection gap, articles with no
        # clusters is the grouping not having run. Both fell through
        # to the stored English here, so on any week the clusterer
        # had not run every subscriber got one English sentence in
        # an otherwise Macedonian message -- and so did the page.
        if not articles:
            return words["opening_nothing"].format(window=window)
        key = f"opening_ungrouped_{plural_category(language, articles)}"
        return words[key].format(articles=articles, window=window)
    multi = sum(1 for story in stories if (story.get("source_count") or 0) >= 2)
    key = f"opening_{plural_category(language, articles)}"
    return words[key].format(
        articles=articles,
        window=window,
        stories=_plural(words, "stories", language, len(stories)),
        multi=multi,
    )


def window_label(payload: dict[str, Any], language: str) -> Optional[str]:
    """The week, with its month named in the reader's language."""
    window = payload.get("window") or {}
    try:
        start = datetime.datetime.fromisoformat(str(window["start"]))
        end = datetime.datetime.fromisoformat(str(window["end"]))
    except (KeyError, TypeError, ValueError):
        return None
    last = end - datetime.timedelta(seconds=1)
    months = MONTHS[normalise_language(language)]
    if start.month == last.month:
        return f"{start.day}–{last.day} {months[last.month - 1]} {last.year}"
    return (
        f"{start.day} {months[start.month - 1]} – "
        f"{last.day} {months[last.month - 1]} {last.year}"
    )


def headline(payload: dict[str, Any], stored: SavedBriefing, language: str) -> str:
    """The subject line, which is the one string every reader sees.

    Falls back to the stored English headline rather than guessing:
    a country the table does not name would otherwise be printed as
    its code, and "mk: неделата ..." is worse than English.
    """
    language = normalise_language(language)
    label = window_label(payload, language)
    country = COUNTRY_NAMES.get((stored.country_code or "").lower(), {}).get(language)
    if not label or not country:
        return str(payload.get("headline") or stored.title or "NewsIntel")
    return HEADLINES[language].format(country=country, window=label)


def _reader_paragraphs(payload: dict[str, Any], words: dict[str, str], language: str) -> list[str]:
    """The prose above the stories, or nothing.

    With no model configured the brief's `body` is one paragraph per
    story, each restating the title, the spread and the outlets, and
    each carrying an [S1] evidence marker meant for a model rather
    than for a person. Printing it above the story list gives the
    reader the whole brief twice, the second time with footnote
    markers in it. When a model did write the prose, it is prose and
    the story list below it is its sources, so both belong.
    """
    if (payload.get("generation") or {}).get("mode") == "local":
        return [opening_sentence(payload, words, language)]
    return [str(line) for line in (payload.get("body") or []) if line]


def _plain_body(
    payload: dict[str, Any],
    words: dict[str, str],
    url: str,
    subscriber: BriefSubscriber,
    title: str,
) -> str:
    out: list[str] = []
    if title:
        out += [title, "=" * len(title), ""]
    for paragraph in _reader_paragraphs(payload, words, subscriber.language):
        if paragraph:
            out += [str(paragraph), ""]

    for story in payload.get("stories") or []:
        out.append(f"* {story.get('title') or ''}")
        spread = spread_sentence(story, words)
        if spread:
            out.append(f"  {spread}")
        outlets = story.get("outlets") or []
        if outlets:
            out.append(f"  {words['sources_heading']}: {', '.join(str(o) for o in outlets)}")
        story_url = _safe_url(story.get("lead_url"))
        if story_url:
            out.append(f"  {story_url}")
        out.append("")

    names = payload.get("names") or []
    if names:
        out.append(f"{words['names_heading']}: " + ", ".join(
            str(entry.get("name")) for entry in names if entry.get("name")
        ))
        out.append("")

    disclaimer = words["disclaimer"] if payload.get("disclaimer") else None
    if disclaimer:
        out += [disclaimer, ""]

    out += ["-" * 40]
    out += _footer_lines(words, subscriber)
    out.append(f"{words['unsubscribe']}: {url}")
    return "\n".join(out)


def _html_body(
    payload: dict[str, Any],
    words: dict[str, str],
    url: str,
    subscriber: BriefSubscriber,
    title: str,
) -> str:
    def esc(value: Any) -> str:
        return html.escape(str(value or ""))

    parts = [
        # The MIME part declares utf-8 and a mail client reads that,
        # so the message was never wrong. This is for everything that
        # takes the document out of the envelope -- "view in browser",
        # "save as", a forward that re-wraps it -- where a Cyrillic
        # brief with no charset of its own becomes mojibake.
        "<!doctype html><html><head><meta charset=\"utf-8\"></head>"
        "<body style=\"margin:0;padding:24px 16px;"
        "background:#faf9f7\">"
        "<div style=\"max-width:34rem;margin:0 auto;font-family:-apple-system,"
        "BlinkMacSystemFont,'Segoe UI',sans-serif;font-size:15px;line-height:1.55;"
        "color:#1c1917\">"
    ]
    if title:
        parts.append(
            f"<h1 style=\"font-size:20px;line-height:1.3;margin:0 0 16px\">{esc(title)}</h1>"
        )
    for paragraph in _reader_paragraphs(payload, words, subscriber.language):
        if paragraph:
            parts.append(f"<p style=\"margin:0 0 14px\">{esc(paragraph)}</p>")

    for story in payload.get("stories") or []:
        story_url = _safe_url(story.get("lead_url"))
        title = esc(story.get("title"))
        heading = (
            f"<a href=\"{html.escape(story_url, quote=True)}\" "
            f"style=\"color:#1c1917\">{title}</a>"
            if story_url else title
        )
        outlets = ", ".join(esc(outlet) for outlet in (story.get("outlets") or []))
        parts.append(
            "<div style=\"margin:0 0 18px;padding:12px 14px;background:#fff;"
            "border-left:3px solid #b45309;border-radius:4px\">"
            f"<div style=\"font-weight:600;margin-bottom:4px\">{heading}</div>"
            f"<div style=\"font-size:13px;color:#57534e\">{esc(spread_sentence(story, words))}</div>"
            + (
                f"<div style=\"font-size:12px;color:#78716c;margin-top:4px\">"
                f"{esc(words['sources_heading'])}: {outlets}</div>"
                if outlets else ""
            )
            + "</div>"
        )

    names = [entry.get("name") for entry in (payload.get("names") or []) if entry.get("name")]
    if names:
        parts.append(
            f"<p style=\"font-size:13px;color:#57534e\"><strong>"
            f"{esc(words['names_heading'])}:</strong> "
            + ", ".join(esc(name) for name in names) + "</p>"
        )

    disclaimer = words["disclaimer"] if payload.get("disclaimer") else None
    if disclaimer:
        parts.append(
            f"<p style=\"font-size:12px;color:#78716c;border-top:1px solid #e7e5e4;"
            f"padding-top:12px\">{esc(disclaimer)}</p>"
        )

    footer = "<br>".join(esc(line) for line in _footer_lines(words, subscriber))
    parts.append(
        f"<p style=\"font-size:12px;color:#78716c\">{footer}<br>"
        f"<a href=\"{html.escape(url, quote=True)}\" style=\"color:#78716c\">"
        f"{esc(words['unsubscribe'])}</a></p>"
    )
    parts.append("</div></body></html>")
    return "".join(parts)


# ── The send ──────────────────────────────────────────────────────────

@dataclasses.dataclass
class SendReport:
    briefing_id: Optional[int]
    country_code: str
    sent: int = 0
    failed: int = 0
    skipped_reason: Optional[str] = None

    def as_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def send_weekly_brief(
    db: Session,
    *,
    country_code: str = "mk",
    stored: Optional[SavedBriefing] = None,
    transport: Optional[Transport] = None,
    commit_every: int = 20,
) -> SendReport:
    """Mail the week's brief to everyone who confirmed.

    Refuses rather than improvises. There is no useful partial version
    of this: a newsletter sent from an unconfigured address, or without
    the sender's identity in it, is one that cannot be replied to and
    should not have gone out. Each refusal names itself in
    `skipped_reason` so the scheduler logs why nothing was sent, which
    is the failure that otherwise looks exactly like an empty list.
    """
    from src.intelligence import weekly_brief as weekly

    if stored is None:
        stored = weekly.latest(db, country_code=country_code)
    if stored is None:
        return SendReport(None, country_code, skipped_reason="no_brief_published")
    if not settings.brief_email_enabled:
        return SendReport(stored.id, country_code, skipped_reason="disabled")
    if not (settings.brief_email_from or settings.sender_email):
        return SendReport(stored.id, country_code, skipped_reason="no_from_address")
    if not _identity_line():
        return SendReport(stored.id, country_code, skipped_reason="no_sender_identity")

    audience = recipients(db, country_code=country_code, briefing_id=stored.id)
    if not audience:
        return SendReport(stored.id, country_code, skipped_reason="no_recipients")

    owns_transport = transport is None
    transport = transport or smtp_transport()
    report = SendReport(stored.id, country_code)
    try:
        for index, subscriber in enumerate(audience, start=1):
            token = issue_unsubscribe_token(subscriber)
            try:
                transport.send(brief_message(subscriber, stored, token))
            except Exception as error:
                subscriber.send_failures = (subscriber.send_failures or 0) + 1
                report.failed += 1
                logger.error(
                    "brief_email_failed",
                    subscriber_id=subscriber.id,
                    briefing_id=stored.id,
                    error=str(error),
                )
                continue
            # Written per message, not at the end: a crash at message
            # four hundred must not mail the first four hundred again.
            subscriber.last_sent_briefing_id = stored.id
            subscriber.last_sent_at = utc_now()
            report.sent += 1
            if index % max(1, commit_every) == 0:
                db.commit()
    finally:
        db.commit()
        if owns_transport:
            transport.close()

    logger.info(
        "brief_email_sent",
        briefing_id=stored.id,
        country_code=country_code,
        sent=report.sent,
        failed=report.failed,
    )
    return report
