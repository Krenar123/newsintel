"""The weekly brief, in somebody's inbox.

The brief has been published since 27 November and nothing mailed it.
This is the half that does, and almost everything that can go wrong
with it goes wrong in somebody else's mailbox, where nobody here will
see it. So these are the failures worth holding still:

  mail sent to an address that never asked for it -- anybody can type
  anybody's address into a public form, and a list built on a single
  opt-in is a list of addresses somebody typed;
  an unsubscribe link that is not the reader's own, so leaving the
  list removes somebody else, or nobody;
  an unsubscribe that a mail provider's link scanner performs on the
  reader's behalf, taking them off a list they never left;
  a form that answers differently for an address that is on the list
  and one that is not, which turns a newsletter sign-up into a way to
  ask whether a named journalist reads this;
  a scraped headline carrying a `javascript:` link into an anchor in
  somebody's mail client;
  a send that fails half way and mails the first half twice.

Every test here uses a transport that keeps the messages instead of
sending them, so the composition is real and no SMTP server exists.
"""

import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.api import main
from src.clock import utc_now
from src.delivery import brief_email
from src.models.database import (
    BriefSubscriber,
    BriefSubscriberStatus,
    SavedBriefing,
)

PASSWORD = "Str0ng-Passw0rd!"


@pytest.fixture
def db(tmp_path):
    from src.models.database import Base, get_engine, get_session_factory

    engine = get_engine(f"sqlite:///{tmp_path / 'brief.db'}")
    Base.metadata.create_all(engine)
    session = get_session_factory(engine)()
    yield session
    session.close()


@pytest.fixture
def mailing(monkeypatch):
    """A configured sender, with nowhere for mail to actually go."""
    monkeypatch.setattr(settings, "brief_email_enabled", True)
    monkeypatch.setattr(settings, "brief_email_from", "brief@newsintel.test")
    monkeypatch.setattr(
        settings, "brief_email_sender_identity",
        "NewsIntel DOOEL, Skopje, North Macedonia",
    )
    monkeypatch.setattr(settings, "public_base_url", "https://newsintel.test")
    return brief_email.CollectingTransport()


def _brief(db, *, country_code: str = "mk", title: str = "The week") -> SavedBriefing:
    from src.intelligence.weekly_brief import BRIEFING_TYPE

    stored = SavedBriefing(
        title=title,
        briefing_type=BRIEFING_TYPE,
        country_code=country_code,
        payload={
            "headline": "North Macedonia: the week of 23–29 November",
            "opening": "Five stories, two of them carried by one outlet only.",
            "body": ["Five stories, two of them carried by one outlet only."],
            "stories": [{
                "title": "A tender was awarded",
                # Both: `spread` is the English sentence the composer
                # stored, `source_count` is the number it was built
                # from. The renderer has to prefer the number, so a
                # fixture carrying only the sentence would let a
                # renderer that ignores the number pass.
                "spread": "3 outlets reported this.",
                "source_count": 3,
                "outlets": ["Telma", "Sitel", "Brif"],
                "lead_url": "https://telma.test/tender",
            }],
            "names": [{"name": "Ана Петровска", "story_count": 2}],
            "disclaimer": "Every line here comes from a stored article.",
        },
    )
    db.add(stored)
    db.flush()
    return stored


def _confirmed(db, email: str = "reader@example.com", **kwargs) -> BriefSubscriber:
    result = brief_email.subscribe(db, email=email, **kwargs)
    subscriber = brief_email.confirm(db, result.confirm_token)
    assert subscriber is not None
    db.flush()
    return subscriber


# ── Consent ───────────────────────────────────────────────────────────

def test_subscribing_sends_nothing_to_an_unconfirmed_address(db, mailing):
    """A PENDING row is not a subscriber. It is an address somebody
    typed, and the person it belongs to may know nothing about it."""
    stored = _brief(db)
    brief_email.subscribe(db, email="typed-by-somebody-else@example.com")
    db.flush()

    report = brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    assert mailing.messages == []
    assert report.sent == 0
    assert report.skipped_reason == "no_recipients"


def test_the_confirmation_click_is_what_gets_recorded(db):
    """ЗЗЛП, like the GDPR, wants consent the controller can show. The
    row has to carry the words agreed to and when, not just an
    address."""
    result = brief_email.subscribe(
        db, email="reader@example.com", language="mk",
        ip="10.0.0.9", user_agent="Mozilla/5.0",
    )
    pending = result.subscriber
    assert pending.status == BriefSubscriberStatus.PENDING
    assert pending.confirmed_at is None

    subscriber = brief_email.confirm(db, result.confirm_token)
    assert subscriber.status == BriefSubscriberStatus.CONFIRMED
    assert subscriber.confirmed_at is not None
    assert subscriber.consent_ip == "10.0.0.9"
    assert subscriber.consent_user_agent == "Mozilla/5.0"
    # Verbatim, not by reference: rewording the form later must not
    # rewrite what this person agreed to.
    assert subscriber.consent_text == brief_email.CONSENT_TEXT["mk"]


def test_a_spent_confirmation_link_is_spent(db):
    """A confirmation link sits in a mailbox for years.

    Two separate things stop it being reused, and the first version of
    this test only exercised the second: the status gate refuses a
    confirm for a row that is no longer PENDING, which hid whether the
    token was ever cleared. So the token is checked where it lives --
    on the row -- and the revival is checked through the flow.
    """
    result = brief_email.subscribe(db, email="reader@example.com")
    token = result.confirm_token
    subscriber = brief_email.confirm(db, token)
    assert subscriber is not None
    # The credential is spent, so it is not left lying in the table.
    assert subscriber.confirm_token_hash is None
    db.flush()

    brief_email.unsubscribe(db, _reverse(db, "reader@example.com"))
    db.flush()
    # And the old link cannot revive a subscription somebody left.
    assert brief_email.confirm(db, token) is None


def _reverse(db, email: str) -> str:
    """Mint a fresh unsubscribe token for an address, as a send would."""
    subscriber = (
        db.query(BriefSubscriber).filter(BriefSubscriber.email == email).one()
    )
    return brief_email.issue_unsubscribe_token(subscriber)


def test_an_unconfirmed_address_is_deleted_rather_than_kept(db, monkeypatch):
    """An address nobody confirmed is personal data held with nothing
    behind it, and time only makes that worse."""
    monkeypatch.setattr(settings, "brief_pending_expiry_hours", 72)
    result = brief_email.subscribe(db, email="never-confirmed@example.com")
    result.subscriber.confirm_sent_at = utc_now() - datetime.timedelta(days=9)
    db.flush()

    assert brief_email.purge_expired_pending(db) == 1
    db.flush()
    assert db.query(BriefSubscriber).count() == 0


def test_an_expired_confirmation_link_does_not_work(db, monkeypatch):
    monkeypatch.setattr(settings, "brief_pending_expiry_hours", 72)
    result = brief_email.subscribe(db, email="slow@example.com")
    result.subscriber.confirm_sent_at = utc_now() - datetime.timedelta(days=9)
    db.flush()
    assert brief_email.confirm(db, result.confirm_token) is None


def test_unsubscribing_keeps_the_row(db):
    """Deleting it would let the next form submission mail this person
    on the strength of the consent they just withdrew."""
    subscriber = _confirmed(db)
    token = brief_email.issue_unsubscribe_token(subscriber)
    db.flush()

    assert brief_email.unsubscribe(db, token) is not None
    db.flush()
    row = db.query(BriefSubscriber).one()
    assert row.status == BriefSubscriberStatus.UNSUBSCRIBED
    assert row.unsubscribed_at is not None


# ── The message ───────────────────────────────────────────────────────

def test_each_copy_carries_its_own_unsubscribe_link(db, mailing):
    """The failure this guards is one shared link in a batch: one
    reader leaves and takes the list with them, or leaves nobody."""
    stored = _brief(db)
    _confirmed(db, "first@example.com")
    _confirmed(db, "second@example.com")
    db.flush()

    brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    assert len(mailing.messages) == 2
    links = {message["List-Unsubscribe"] for message in mailing.messages}
    assert len(links) == 2, links

    # And each link belongs to the address it was sent to.
    for message in mailing.messages:
        token = message["List-Unsubscribe"].split("token=")[1].rstrip(">")
        left = brief_email.unsubscribe(db, token)
        assert left.email == message["To"]
        db.flush()


def test_the_mail_clients_own_unsubscribe_button_is_offered(db, mailing):
    """Gmail and Yahoo have required one-click of bulk senders since
    2024, and it is where most people look in any case."""
    stored = _brief(db)
    _confirmed(db)
    db.flush()
    brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    message = mailing.messages[0]
    assert message["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert message["List-Unsubscribe"].startswith("<https://newsintel.test/")


def test_a_scraped_link_cannot_put_a_script_in_a_mail_client(db, mailing):
    """Every URL in a brief came off somebody else's web page."""
    stored = _brief(db)
    stored.payload = {
        **stored.payload,
        "stories": [{
            "title": "Hostile <script>alert(1)</script> headline",
            "spread": "One outlet.",
            "outlets": ["Evil"],
            "lead_url": "javascript:alert(document.cookie)",
        }],
    }
    _confirmed(db)
    db.flush()

    brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    html_part = mailing.messages[0].get_body(("html",)).get_content()
    assert "javascript:" not in html_part
    assert "<script>" not in html_part
    # The headline still reaches the reader, escaped.
    assert "&lt;script&gt;" in html_part


def test_the_message_says_who_sent_it_and_why(db, mailing):
    """A commercial mail has to identify its sender, and a reader is
    owed the reason this landed in their inbox."""
    stored = _brief(db)
    _confirmed(db, language="en")
    db.flush()
    brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    text = mailing.messages[0].get_body(("plain",)).get_content()
    assert "NewsIntel DOOEL, Skopje, North Macedonia" in text
    assert "because you confirmed a subscription" in text
    assert "Unsubscribe: https://newsintel.test/" in text


def test_the_brief_is_sent_in_the_language_the_reader_chose(db, mailing):
    stored = _brief(db)
    _confirmed(db, "mk@example.com", language="mk")
    _confirmed(db, "sq@example.com", language="sq")
    db.flush()
    brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    bodies = {
        message["To"]: message.get_body(("plain",)).get_content()
        for message in mailing.messages
    }
    assert "Одјава:" in bodies["mk@example.com"]
    assert "Çregjistrohu:" in bodies["sq@example.com"]
    # Not only the chrome: the sentences the brief composes in English
    # and stores once are rebuilt per copy from the numbers behind
    # them. A Macedonian newsletter whose every headline is Macedonian
    # and whose every second line is "3 outlets reported this" reads
    # like a translation somebody gave up on.
    assert "3 портали го пренеле ова." in bodies["mk@example.com"]
    assert "3 portale e kanë përcjellë këtë." in bodies["sq@example.com"]
    assert "outlets reported this" not in bodies["mk@example.com"]


def test_the_subject_line_is_in_the_readers_language(db, mailing):
    """The headline is stored once, in English, because one brief is
    read by everybody. It is the first and often the only string a
    reader sees, so it is rebuilt per copy from the dates and the
    country code rather than sent as composed."""
    stored = _brief(db)
    stored.payload = {
        **stored.payload,
        "window": {"start": "2026-11-23T00:00:00", "end": "2026-11-30T00:00:00"},
    }
    _confirmed(db, "mk@example.com", language="mk")
    _confirmed(db, "sq@example.com", language="sq")
    db.flush()
    brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    subjects = {message["To"]: message["Subject"] for message in mailing.messages}
    assert subjects["mk@example.com"] == "Северна Македонија: неделата 23–29 ноември 2026"
    assert subjects["sq@example.com"] == "Maqedonia e Veriut: java 23–29 nëntor 2026"


def test_a_country_the_table_does_not_name_keeps_the_english_headline(db, mailing):
    """Better English than "rs: неделата ...". The fallback has to be
    the stored headline, not a formatted country code."""
    stored = _brief(db, country_code="rs")
    _confirmed(db, "reader@example.com", language="mk", country_code="rs")
    db.flush()
    brief_email.send_weekly_brief(
        db, country_code="rs", stored=stored, transport=mailing,
    )
    assert mailing.messages[0]["Subject"] == stored.payload["headline"]


def test_the_brief_is_not_printed_twice(db, mailing):
    """With no model configured the brief's body is one paragraph per
    story, restating the title, the spread and the outlets, each with
    an [S1] marker meant for a model. Printed above the story list it
    gives the reader the whole brief twice, with footnotes."""
    stored = _brief(db)
    stored.payload = {
        **stored.payload,
        "generation": {"mode": "local"},
        "article_count": 120,
        "window": {"start": "2026-11-23T00:00:00", "end": "2026-11-30T00:00:00"},
        "body": ["A tender was awarded [S1] 3 outlets reported this. Carried by Telma."],
    }
    _confirmed(db, language="en")
    db.flush()
    brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    text = mailing.messages[0].get_body(("plain",)).get_content()
    assert "[S1]" not in text
    assert text.count("A tender was awarded") == 1
    # Replaced by the one sentence of context the body was hiding.
    assert "120 articles were collected" in text


def test_a_model_written_brief_keeps_its_prose(db, mailing):
    """The other half of the rule: when a model wrote the paragraphs
    they are prose, and the story list below them is its sources."""
    stored = _brief(db)
    stored.payload = {
        **stored.payload,
        "generation": {"mode": "model"},
        "body": ["The week turned on a single tender."],
    }
    _confirmed(db, language="en")
    db.flush()
    brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    text = mailing.messages[0].get_body(("plain",)).get_content()
    assert "The week turned on a single tender." in text


@pytest.mark.parametrize("count,expected", [
    (1, "one"), (2, "other"), (5, "other"), (11, "other"),
    (21, "one"), (101, "one"), (111, "other"), (1201, "one"),
])
def test_macedonian_counts_by_its_own_rule(count, expected):
    """21 статија takes the singular form and 5 статии does not, so
    `== 1` prints the wrong noun four times in ten. The frontend asks
    Intl.PluralRules; the server has no ICU and writes the rule out."""
    assert brief_email.plural_category("mk", count) == expected
    assert brief_email.plural_category("sq", count) == ("one" if count == 1 else "other")


# ── The send ──────────────────────────────────────────────────────────

def test_running_the_send_twice_does_not_mail_the_brief_twice(db, mailing):
    stored = _brief(db)
    _confirmed(db)
    db.flush()

    first = brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    second = brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    assert first.sent == 1
    assert second.sent == 0
    assert second.skipped_reason == "no_recipients"
    assert len(mailing.messages) == 1


def test_a_failure_half_way_does_not_resend_to_the_people_already_reached(db, mailing):
    """The send is keyed per address and written as each message goes
    out, so the retry is a retry rather than a second mailing."""
    stored = _brief(db)
    for index in range(4):
        _confirmed(db, f"reader{index}@example.com")
    db.flush()

    class FailsAfterTwo:
        def __init__(self):
            self.messages = []

        def send(self, message):
            if len(self.messages) == 2:
                raise OSError("connection reset")
            self.messages.append(message)

        def close(self):
            return None

    broken = FailsAfterTwo()
    first = brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=broken,
    )
    assert first.sent == 2 and first.failed == 2

    retry = brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    assert retry.sent == 2
    reached = {message["To"] for message in broken.messages} | {
        message["To"] for message in mailing.messages
    }
    assert len(reached) == 4


def test_nothing_is_sent_without_a_sender_identity(db, mailing, monkeypatch):
    """Half-configured is worse than off: the message goes out signed
    by a product name, from an address nobody can reply to."""
    monkeypatch.setattr(settings, "brief_email_sender_identity", None)
    stored = _brief(db)
    _confirmed(db)
    db.flush()
    report = brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    assert report.skipped_reason == "no_sender_identity"
    assert mailing.messages == []


def test_nothing_is_sent_while_email_is_switched_off(db, mailing, monkeypatch):
    monkeypatch.setattr(settings, "brief_email_enabled", False)
    stored = _brief(db)
    _confirmed(db)
    db.flush()
    report = brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    assert report.skipped_reason == "disabled"
    assert mailing.messages == []


def test_a_country_gets_its_own_list(db, mailing):
    stored = _brief(db, country_code="mk")
    _confirmed(db, "mk@example.com", country_code="mk")
    _confirmed(db, "rs@example.com", country_code="rs")
    db.flush()
    brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    assert [m["To"] for m in mailing.messages] == ["mk@example.com"]


# ── The public routes ─────────────────────────────────────────────────
#
# These run the real endpoints, because the rules they enforce -- what
# the form is allowed to reveal, what a GET is allowed to do -- live in
# the routing layer and not in the module above.

@pytest.fixture(scope="module")
def api(tmp_path_factory):
    original = settings.database_url
    settings.database_url = f"sqlite:///{tmp_path_factory.mktemp('api') / 'brief.db'}"
    with TestClient(main.app) as client:
        yield client
    settings.database_url = original


@pytest.fixture
def configured(monkeypatch):
    sent: list = []

    class Stub:
        def send(self, message):
            sent.append(message)

        def close(self):
            return None

    monkeypatch.setattr(settings, "brief_email_enabled", True)
    monkeypatch.setattr(settings, "brief_email_from", "brief@newsintel.test")
    monkeypatch.setattr(
        settings, "brief_email_sender_identity", "NewsIntel DOOEL, Skopje",
    )
    monkeypatch.setattr(settings, "public_base_url", "https://newsintel.test")
    monkeypatch.setattr(brief_email, "smtp_transport", lambda: Stub())
    # The sign-up throttle shares the login-attempt table, and these
    # tests sign up more often than a person would.
    monkeypatch.setattr(settings, "login_max_attempts", 100)
    return sent


def test_the_form_answers_the_same_whoever_is_asking(api, configured):
    """Otherwise the sign-up form is a way to ask whether a named
    journalist is on a political newsletter's list."""
    first = api.post("/api/v1/briefs/weekly/subscribe", json={
        "email": "enumerate@example.com", "consent": True,
    })
    again = api.post("/api/v1/briefs/weekly/subscribe", json={
        "email": "enumerate@example.com", "consent": True,
    })
    nonsense = api.post("/api/v1/briefs/weekly/subscribe", json={
        "email": "not-an-address", "consent": True,
    })
    assert first.status_code == again.status_code == nonsense.status_code == 200
    assert first.json() == again.json() == nonsense.json()


def test_the_consent_box_has_no_default(api, configured):
    """A pre-ticked box is not consent, and a form that forgets the
    field has to fail rather than sign somebody up quietly."""
    missing = api.post("/api/v1/briefs/weekly/subscribe", json={
        "email": "nobox@example.com",
    })
    refused = api.post("/api/v1/briefs/weekly/subscribe", json={
        "email": "unticked@example.com", "consent": False,
    })
    assert missing.status_code == 422
    assert refused.status_code == 422


def test_opening_the_unsubscribe_link_does_not_unsubscribe_anybody(api, configured):
    """A mail provider's link scanner fetches every URL in a message.
    If the GET did the work, readers would be taken off a list they
    never left, and nobody would know why the numbers fell."""
    api.post("/api/v1/briefs/weekly/subscribe", json={
        "email": "scanned@example.com", "consent": True,
    })
    confirm_token = _token_from(configured[-1], "confirm")
    api.get("/api/v1/briefs/weekly/confirm", params={"token": confirm_token})

    session = main.SessionFactory()
    try:
        subscriber = (
            session.query(BriefSubscriber)
            .filter(BriefSubscriber.email == "scanned@example.com").one()
        )
        token = brief_email.issue_unsubscribe_token(subscriber)
        session.commit()
    finally:
        session.close()

    opened = api.get("/api/v1/briefs/weekly/unsubscribe", params={"token": token})
    assert opened.status_code == 200
    assert "<form method=\"post\"" in opened.text

    session = main.SessionFactory()
    try:
        assert session.query(BriefSubscriber).filter(
            BriefSubscriber.email == "scanned@example.com"
        ).one().status == BriefSubscriberStatus.CONFIRMED
    finally:
        session.close()

    posted = api.post("/api/v1/briefs/weekly/unsubscribe", params={"token": token})
    assert posted.status_code == 200

    session = main.SessionFactory()
    try:
        assert session.query(BriefSubscriber).filter(
            BriefSubscriber.email == "scanned@example.com"
        ).one().status == BriefSubscriberStatus.UNSUBSCRIBED
    finally:
        session.close()


def _token_from(message, kind: str) -> str:
    body = message.get_body(("plain",)).get_content()
    for line in body.splitlines():
        if f"/{kind}?token=" in line:
            return line.split("token=")[1].strip()
    raise AssertionError(f"no {kind} link in the message")


def test_nothing_is_stored_when_the_confirmation_cannot_be_sent(api, monkeypatch):
    """A pending row whose confirmation never went out is an address
    held for no reason and a person waiting for mail forever."""
    monkeypatch.setattr(settings, "brief_email_enabled", False)
    monkeypatch.setattr(settings, "login_max_attempts", 100)
    response = api.post("/api/v1/briefs/weekly/subscribe", json={
        "email": "undeliverable@example.com", "consent": True,
    })
    assert response.status_code == 503

    session = main.SessionFactory()
    try:
        assert session.query(BriefSubscriber).filter(
            BriefSubscriber.email == "undeliverable@example.com"
        ).count() == 0
    finally:
        session.close()


def test_the_subscriber_route_counts_rather_than_lists(api):
    """Nobody needs a route that prints a political newsletter's
    subscriber addresses, and a route that exists is one that leaks."""
    source = Path(main.__file__).read_text(encoding="utf-8")
    body = source[source.index("def weekly_brief_subscriber_counts("):]
    body = body[:body.index("\n@app.")]
    assert "BriefSubscriber.email" not in body
    assert "func.count" in body


def test_the_html_says_what_encoding_it_is_in(db, mailing):
    """The MIME part declares utf-8 and a mail client reads that, so
    the message is correct in an inbox. Everything that takes the
    document out of the envelope -- "view in browser", "save as", a
    forward that re-wraps it -- reads the document instead, and a
    Cyrillic brief with no charset of its own arrives as mojibake."""
    stored = _brief(db)
    _confirmed(db, language="mk")
    db.flush()
    brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    message = mailing.messages[0]
    assert message.get_body(("html",)).get_content_charset() == "utf-8"
    assert '<meta charset="utf-8">' in message.get_body(("html",)).get_content()


def test_the_unconfirmed_warning_is_in_the_readers_language(db, mailing):
    """The disclaimer is the one sentence in the brief that has to be
    read: it is what stops a single portal's claim being taken as a
    confirmed fact. It is the last line that should arrive in a
    language the reader did not choose."""
    stored = _brief(db)
    _confirmed(db, "mk@example.com", language="mk")
    db.flush()
    brief_email.send_weekly_brief(
        db, country_code="mk", stored=stored, transport=mailing,
    )
    text = mailing.messages[0].get_body(("plain",)).get_content()
    assert "не е потврдена од никој друг" in text
    assert "has not been confirmed" not in text
