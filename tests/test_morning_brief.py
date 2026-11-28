# -*- coding: utf-8 -*-
"""What arrives at 07:00.

The scheduler has fired a job at 07:00 since it was written. What it
sent was a country-wide PDF whose email body carried three statistics --
Articles, Sources, Key Figures -- each of them the literal integer 0,
written into the template data by the job itself, over an empty list of
stories, under an "Unsubscribe" link pointing at "#".

Measured on a database holding five overnight articles that name the
subscriber's own watchlist entry: the message mentioned none of them and
announced three zeros.

Finding that led to two more, both upstream of the mail:

- `matching_watchlist_articles` and `articles_for_watchlist_item` --
  the two functions in one module whose docstring says every
  client-facing surface selects through it -- disagreed about what
  matched. An ENTITY item with no registry id contributed no condition
  at all to the first and matched by text in the second, so the brief
  said "No stored articles matched this watchlist" beside a risk panel
  counting five.
- `build_brief_summary` named the same subject twice when nothing
  confident led the brief: "Coverage matched X ... Also active: X."
"""

import datetime as dt

import pytest
from jinja2 import Template

from config import settings
from src.clock import utc_now
from src.delivery import daily_brief_email as daily
from src.delivery.email_sender import EMAIL_TEMPLATE
from src.intelligence.situation import build_brief_summary
from src.models.database import (
    Article,
    Client,
    ClientType,
    ClientWatchlistItem,
    Source,
    SubscriptionPlan,
    WatchlistItemType,
    create_all_tables,
    get_engine,
    get_session_factory,
)
from src.search.client_articles import (
    articles_for_watchlist_item,
    matching_watchlist_articles,
)
from src.search.normalization import search_blob

TITLES = [
    "Мицкоски обвини дека опозицијата лаже за буџетот",
    "Реакција: Мицкоски нема докази за своите тврдења",
    "Спорна изјава за Мицкоски на вчерашната прес-конференција",
    "Мицкоски одговори на обвинувањата",
    "Анализа: што значи спорот околу Мицкоски",
]

INTERNALS = (
    "risk_score", "attack_details", "watchlist_item_id",
    "response_assist_enabled", "unattributed_attacks", "attack_categories",
)


@pytest.fixture
def db(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path}/morning.db")
    create_all_tables(engine)
    return get_session_factory(engine)()


@pytest.fixture
def overnight(db):
    """Five articles from the night, and the account they are about."""
    now = utc_now()
    source = Source(
        name="Sitel", url="https://sitel.com.mk",
        country_code="mk", language="mk",
    )
    db.add(source)
    db.flush()
    for index, title in enumerate(TITLES):
        db.add(Article(
            source_id=source.id, title=title,
            url=f"https://sitel.com.mk/{index}", content=title,
            search_text=search_blob(title, title), language="mk",
            content_hash=f"overnight-{index}", word_count=20,
            published_at=now - dt.timedelta(hours=index + 1),
            is_processed=True,
        ))
    figure = Client(
        name="Христијан Мицкоски", email="office@example.com",
        client_type=ClientType.POLITICAL_FIGURE, plan=SubscriptionPlan.PRO,
        country_code="mk", language="mk",
    )
    db.add(figure)
    db.flush()
    # No entity_id: the watchlist route takes one from the caller and
    # resolves nothing itself, so this is what an operator typing a
    # name actually creates.
    item = ClientWatchlistItem(
        client_id=figure.id, item_type=WatchlistItemType.ENTITY,
        label="Христијан Мицкоски", value="Мицкоски",
    )
    db.add(item)
    db.commit()
    return {"client": figure, "item": item, "source": source}


def _plain(message) -> str:
    return message.get_body(preferencelist=("plain",)).get_payload(decode=True).decode()


def _send(db, **kwargs):
    transport = daily.CollectingTransport()
    report = daily.send_daily_briefs(
        db, country_code="mk", transport=transport, **kwargs
    )
    return report, transport.messages


class TestTheTwoAnswers:
    """One module, one question, two answers."""

    def test_both_matchers_agree_on_an_unresolved_entity(self, db, overnight):
        since = utc_now() - dt.timedelta(days=1)
        through_the_brief = matching_watchlist_articles(
            db, overnight["client"], [overnight["item"]], since, limit=20,
        )
        through_the_risk_panel = articles_for_watchlist_item(
            db, overnight["item"], since,
        )
        assert len(through_the_brief) == len(through_the_risk_panel) == len(TITLES)

    def test_a_resolved_item_matches_by_its_entity_as_well_as_its_text(
        self, db, overnight,
    ):
        """An id adds to the text; it does not replace it.

        Written the other way round first, on the reasoning that a
        registry id is the better signal and should win. Measured on the
        processed corpus, that reasoning loses articles: "Венко Филипче"
        matched 29 by text and 22 by id, and the ten the id missed were
        Albanian-language articles spelling him "Filipçe", a surface
        form the registry has not learned. A client watching a name must
        never see less than they saw yesterday.
        """
        from src.models.database import Entity, EntityMention, EntityType

        entity = Entity(name="Друг човек", canonical_name="друг човек",
                        entity_type=EntityType.PERSON)
        db.add(entity)
        db.flush()
        # One article mentions the entity and says nothing a text match
        # would catch; the other five carry the typed word.
        source = overnight["source"]
        only_by_entity = Article(
            source_id=source.id, title="Нешто сосема друго",
            url="https://sitel.com.mk/by-entity", content="Нешто сосема друго",
            search_text=search_blob("Нешто сосема друго", "Нешто сосема друго"),
            language="mk", content_hash="by-entity", word_count=20,
            published_at=utc_now() - dt.timedelta(hours=2), is_processed=True,
        )
        db.add(only_by_entity)
        db.flush()
        db.add(EntityMention(
            entity_id=entity.id, article_id=only_by_entity.id, mention_count=1,
        ))
        other_client = Client(
            name="Друга сметка", email="other@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.BASIC, country_code="mk", language="mk",
        )
        db.add(other_client)
        db.flush()
        item = ClientWatchlistItem(
            client_id=other_client.id, item_type=WatchlistItemType.ENTITY,
            label="Друг човек", value="Мицкоски", entity_id=entity.id,
        )
        db.add(item)
        db.commit()

        matched = matching_watchlist_articles(
            db, other_client, [item], utc_now() - dt.timedelta(days=1), limit=50,
        )
        ids = {row.id for row in matched}
        assert only_by_entity.id in ids, "the registry id found nothing"
        assert len(ids) == len(TITLES) + 1, "the text stopped being matched"

    def test_the_risk_panel_agrees_with_the_brief_for_a_resolved_item(
        self, db, overnight,
    ):
        """Both functions, same rule. This is what the module is for."""
        from src.models.database import Entity, EntityMention, EntityType

        entity = Entity(name="Друг човек", canonical_name="друг човек",
                        entity_type=EntityType.PERSON)
        db.add(entity)
        db.flush()
        article = db.query(Article).order_by(Article.id.asc()).first()
        db.add(EntityMention(
            entity_id=entity.id, article_id=article.id, mention_count=1,
        ))
        other_client = Client(
            name="Трета сметка", email="third@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.BASIC, country_code="mk", language="mk",
        )
        db.add(other_client)
        db.flush()
        item = ClientWatchlistItem(
            client_id=other_client.id, item_type=WatchlistItemType.ENTITY,
            label="Друг човек", value="Мицкоски", entity_id=entity.id,
        )
        db.add(item)
        db.commit()

        since = utc_now() - dt.timedelta(days=1)
        brief = matching_watchlist_articles(db, other_client, [item], since, limit=50)
        panel = articles_for_watchlist_item(db, item, since)
        assert {row.id for row in brief} == {row[0].id for row in panel}


class TestTheSummarySaysEachSubjectOnce:
    def test_one_subject_is_not_also_active_against_itself(self):
        summary = build_brief_summary(
            watchlist_size=1,
            risk_items=[{
                "label": "Христијан Мицкоски", "severity": "medium",
                "article_count": 5, "attack_count": 0, "attack_details": [],
            }],
            article_count=5, source_count=1, days=1,
        )
        assert summary["text"].count("Христијан Мицкоски") == 1
        assert "Also active" not in summary["text"]

    def test_a_second_subject_is_still_reported(self):
        summary = build_brief_summary(
            watchlist_size=2,
            risk_items=[
                {"label": "Еден", "severity": "high", "article_count": 3,
                 "attack_count": 0, "attack_details": []},
                {"label": "Двајца", "severity": "low", "article_count": 1,
                 "attack_count": 0, "attack_details": []},
            ],
            article_count=4, source_count=2, days=1,
        )
        assert "Еден" in summary["text"]
        assert "Двајца" in summary["text"]


class TestTheBriefCarriesTheNight:
    def test_every_overnight_article_is_named(self, db, overnight):
        report, messages = _send(db)
        assert report.sent == 1
        body = _plain(messages[0])
        for title in TITLES:
            assert title in body, f"{title!r} is not in the brief"

    def test_each_article_carries_its_outlet_and_link(self, db, overnight):
        _, messages = _send(db)
        body = _plain(messages[0])
        assert "Sitel" in body
        assert "https://sitel.com.mk/0" in body

    def test_the_subject_leads_with_the_headline(self, db, overnight):
        _, messages = _send(db)
        assert "Мицкоски" in messages[0]["Subject"]

    def test_it_goes_to_the_address_on_the_account(self, db, overnight):
        _, messages = _send(db)
        assert "office@example.com" in messages[0]["To"]

    def test_it_is_marked_as_automated(self, db, overnight):
        """So a mailbox provider files it as what it is."""
        _, messages = _send(db)
        assert messages[0]["Auto-Submitted"] == "auto-generated"

    def test_the_email_and_the_screen_are_the_same_brief(self, db, overnight):
        """One composer feeds both, so they cannot drift apart."""
        from src.api.main import compose_client_daily_brief

        brief = compose_client_daily_brief(db, overnight["client"], days=1)
        _, messages = _send(db)
        assert brief.headline in messages[0]["Subject"]


class TestNothingInternalLeaves:
    def test_a_risk_line_does_not_carry_the_whole_record(self, db, overnight):
        """Risk items are dicts holding the internal row.

        Reached for as attributes they miss, fall through to `str()` and
        put ids, scores and attack detail into a client's inbox.
        """
        _, messages = _send(db)
        # Decoded, not str(message): a Cyrillic body is base64 in the
        # raw message, so a check against the envelope would pass while
        # the reader sees the whole record.
        bodies = [
            part.get_payload(decode=True).decode()
            for part in messages[0].walk()
            if part.get_content_maintype() == "text"
        ]
        assert bodies
        for body in bodies:
            for field in INTERNALS:
                assert field not in body, f"{field} leaked into the brief"

    def test_the_risk_line_still_says_the_name_and_severity(self, db, overnight):
        _, messages = _send(db)
        body = _plain(messages[0])
        assert "medium" in body


class TestAQuietNight:
    def test_a_brief_still_arrives(self, db):
        """A morning with no mail is indistinguishable from a dead monitor."""
        client = Client(
            name="Тивка сметка", email="quiet@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.BASIC, country_code="mk", language="mk",
        )
        db.add(client)
        db.flush()
        db.add(ClientWatchlistItem(
            client_id=client.id, item_type=WatchlistItemType.ENTITY,
            label="Никој", value="Никој",
        ))
        db.commit()
        report, messages = _send(db)
        assert report.sent == 1
        assert daily.chrome("mk")["nothing"] in _plain(messages[0])


class TestWhoGetsOne:
    def test_an_account_without_an_address_is_skipped_not_failed(self, db, overnight):
        db.add(Client(
            name="Без адреса", email=None,
            client_type=ClientType.POLITICAL_PARTY,
            plan=SubscriptionPlan.BASIC, country_code="mk", language="mk",
        ))
        db.commit()
        report, messages = _send(db)
        assert report.skipped_no_address == 1
        assert report.failed == 0
        assert len(messages) == 1

    def test_an_account_that_said_no_is_skipped(self, db, overnight):
        client = overnight["client"]
        client.settings_json = {daily.SETTING: False}
        db.commit()
        report, messages = _send(db)
        assert report.skipped_opted_out == 1
        assert messages == []

    def test_an_account_that_never_said_anything_gets_one(self, db, overnight):
        """A missing key is a new account, not a refusal."""
        assert (overnight["client"].settings_json or {}).get(daily.SETTING) is None
        report, _ = _send(db)
        assert report.sent == 1

    def test_an_inactive_account_gets_none(self, db, overnight):
        overnight["client"].is_active = False
        db.commit()
        report, messages = _send(db)
        assert report.sent == 0 and messages == []

    def test_another_country_is_not_sent_to(self, db, overnight):
        db.add(Client(
            name="Serbian desk", email="rs@example.com",
            client_type=ClientType.POLITICAL_PARTY,
            plan=SubscriptionPlan.BASIC, country_code="rs", language="mk",
        ))
        db.commit()
        report, messages = _send(db)
        assert report.sent == 1
        assert all("rs@example.com" not in message["To"] for message in messages)


class TestOneBadAccountDoesNotStopTheRound:
    def test_the_others_still_go_out(self, db, overnight):
        second = Client(
            name="Втора сметка", email="second@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.BASIC, country_code="mk", language="mk",
        )
        db.add(second)
        db.commit()

        def compose(session, client, days=1):
            if client.id == overnight["client"].id:
                raise RuntimeError("this one is broken")
            from src.api.main import compose_client_daily_brief
            return compose_client_daily_brief(session, client, days=days)

        report, messages = _send(db, compose=compose)
        assert report.failed == 1
        assert report.sent == 1
        assert "second@example.com" in messages[0]["To"]
        assert any("this one is broken" in error for error in report.errors)


def _scheduler_module():
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location(
        "newsintel_scheduler_morning", "scripts/scheduler.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["newsintel_scheduler_morning"] = module
    spec.loader.exec_module(module)
    return module


class TestTheCountryReportStopsSayingZero:
    """The other thing that fires at 07:00."""

    @pytest.fixture
    def with_a_neighbour(self, db, overnight):
        """A second country's articles, so a missing filter shows."""
        now = utc_now()
        other = Source(
            name="Beograd portal", url="https://rs.example",
            country_code="rs", language="sr",
        )
        db.add(other)
        db.flush()
        for index in range(11):
            db.add(Article(
                source_id=other.id, title=f"Srpska vest {index}",
                url=f"https://rs.example/{index}", content="Srpska vest",
                search_text=search_blob("Srpska vest", "Srpska vest"),
                language="sr", content_hash=f"rs-{index}", word_count=20,
                published_at=now - dt.timedelta(hours=index + 1),
                is_processed=True,
            ))
        db.commit()
        return db

    def test_the_counts_are_what_this_country_s_window_holds(self, with_a_neighbour):
        scheduler = _scheduler_module()
        now = utc_now()
        counts = scheduler._report_counts(
            with_a_neighbour, "mk",
            now - dt.timedelta(days=1), now + dt.timedelta(minutes=1),
        )
        assert counts["articles"] == len(TITLES)
        assert counts["sources"] == 1

    def test_the_subscriber_is_not_told_there_were_none(
        self, with_a_neighbour, tmp_path, monkeypatch,
    ):
        """What actually lands in the inbox, not what a helper returns.

        The three statistics were written into the template data by the
        job as literal zeros, so a helper that counts correctly proves
        nothing about the message.
        """
        import re
        import smtplib

        from src.models.database import (
            Entity, EntityMention, EntityType, Subscription, SubscriptionFrequency,
        )

        session = with_a_neighbour
        # One named figure, so "Key Figures" has something true to say.
        figure = Entity(name="Христијан Мицкоски", canonical_name="христијан мицкоски",
                        entity_type=EntityType.PERSON)
        session.add(figure)
        session.flush()
        session.add(EntityMention(
            entity_id=figure.id,
            article_id=session.query(Article).order_by(Article.id.asc()).first().id,
            mention_count=1,
        ))
        session.add(Subscription(
            email="press@example.com", name="Press office",
            country_code="mk", frequency=SubscriptionFrequency.DAILY,
        ))
        session.commit()

        sent = []

        class FakeSMTP:
            def __init__(self, *args, **kwargs): pass
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def starttls(self): pass
            def login(self, *args): pass
            def send_message(self, message): sent.append(message)

        monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
        monkeypatch.setattr(settings, "reports_dir", tmp_path)

        scheduler = _scheduler_module()
        monkeypatch.setattr(scheduler, "SessionFactory", lambda: session)
        monkeypatch.setattr(scheduler, "SEND_EMAIL", True)
        scheduler.job_send_reports("daily")

        assert len(sent) == 1, "the daily report did not go out"
        html = ""
        for part in sent[0].walk():
            if part.get_content_type() == "text/html":
                html = part.get_payload(decode=True).decode()
        assert html
        tiles = re.findall(r'color:\s*#e94560;">(\d+)</div>', html)
        assert tiles, "the statistics block is not in the message"
        # Articles, Sources, Key Figures -- in this window: the five
        # overnight articles from one outlet naming one figure, and not
        # the eleven Serbian ones.
        assert tiles == [str(len(TITLES)), "1", "1"], tiles

    def test_the_body_never_renders_a_dead_unsubscribe_link(self):
        """An Unsubscribe pointing at "#" is a button that does nothing."""
        rendered = Template(EMAIL_TEMPLATE).render(
            title="t", subtitle="s", frequency="daily", country="MK",
            date_range="x", total_articles=5, total_sources=2,
            total_entities=3, categories={}, pdf_attached=True,
            unsubscribe_url="", unsubscribe_note="Reply to this message to stop.",
        )
        assert 'href="#"' not in rendered
        assert "Reply to this message to stop." in rendered

    def test_a_real_link_is_still_rendered(self):
        rendered = Template(EMAIL_TEMPLATE).render(
            title="t", subtitle="s", frequency="daily", country="MK",
            date_range="x", total_articles=5, total_sources=2,
            total_entities=3, categories={}, pdf_attached=True,
            unsubscribe_url="https://example.com/stop", unsubscribe_note="",
        )
        assert 'href="https://example.com/stop"' in rendered


class TestTheOperatorRoutes:
    """Turning it off, and seeing what would go out."""

    @pytest.fixture
    def api(self, tmp_path_factory):
        from fastapi.testclient import TestClient
        from src.api import main

        url = f"sqlite:///{tmp_path_factory.mktemp('api') / 'morning.db'}"
        original = settings.database_url
        settings.database_url = url
        with TestClient(main.app) as client:
            yield client, main
        settings.database_url = original

    @pytest.fixture
    def staff(self, api):
        from src.models.database import User, UserRole

        client, main = api
        session = main.SessionFactory()
        try:
            account = Client(
                name="Утринска сметка", email="morning@example.com",
                client_type=ClientType.POLITICAL_FIGURE,
                plan=SubscriptionPlan.PRO, country_code="mk", language="mk",
            )
            session.add(account)
            session.flush()
            session.add(ClientWatchlistItem(
                client_id=account.id, item_type=WatchlistItemType.ENTITY,
                label="Мицкоски", value="Мицкоски",
            ))
            session.add(User(
                email="ops@example.com", name="Ops",
                password_hash=main._hash_password("Str0ng-Passw0rd!"),
                role=UserRole.ADMIN,
            ))
            session.commit()
            account_id = account.id
        finally:
            session.close()
        login = client.post("/api/v1/auth/login", json={
            "email": "ops@example.com", "password": "Str0ng-Passw0rd!",
        })
        assert login.status_code == 200, login.text
        return {
            "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
            "client_id": account_id,
        }

    def test_turning_it_off_sticks(self, api, staff):
        """settings_json is a JSON column.

        Edited in place, SQLAlchemy sees no change and writes nothing,
        so the setting reads back as whatever it was.
        """
        client, main = api
        off = client.post(
            f"/api/v1/admin/clients/{staff['client_id']}/daily-brief?enabled=false",
            headers=staff["headers"],
        )
        assert off.status_code == 200, off.text
        assert off.json()["daily_brief_email"] is False

        session = main.SessionFactory()
        try:
            stored = session.get(Client, staff["client_id"])
            assert daily.wants_the_brief(stored) is False
        finally:
            session.close()

    def test_turning_it_back_on_sticks(self, api, staff):
        client, _ = api
        client.post(
            f"/api/v1/admin/clients/{staff['client_id']}/daily-brief?enabled=false",
            headers=staff["headers"],
        )
        back = client.post(
            f"/api/v1/admin/clients/{staff['client_id']}/daily-brief?enabled=true",
            headers=staff["headers"],
        )
        assert back.json()["daily_brief_email"] is True

    def test_a_client_cannot_change_it(self, api, staff):
        client, _ = api
        refused = client.post(
            f"/api/v1/admin/clients/{staff['client_id']}/daily-brief?enabled=false",
        )
        assert refused.status_code in (401, 403)

    def test_the_send_route_defaults_to_sending_nothing(self, api, staff):
        """The one route that puts something in a client's inbox."""
        client, _ = api
        response = client.post(
            "/api/v1/admin/briefs/daily/send", headers=staff["headers"],
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["dry_run"] is True
        assert body["would_send"] == body["sent"] == 1
        assert body["subjects"] and body["subjects"][0]
