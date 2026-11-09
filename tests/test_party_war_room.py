"""Walking a party's war room, as a party's comms desk would.

A party watches its own leader, its ministers, the topics it will be
asked about -- and its opponents. Four things went wrong because the
code treated all four the same, or treated a burst as corroboration:

The war room's top item was the party's own opponent, "critical:
prepare response pack now, preserve evidence and escalate for legal
review", on five articles with zero attack signals. Negative coverage
of an opponent is not an allegation against the client.

The tile captioned "needs action" counted every watchlist item with
any coverage at all, including a neutral policy story.

Three portals running one accusation inside half an hour were filed
as three verified facts -- the strongest word this product uses.

And the press-question generator that raises single-source material
was handed the wrong dictionary key, so it returned nothing on
briefings where most of the evidence was single-source.
"""

import datetime

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.clock import utc_now
from src.api import main
from src.api.main import _risk_severity, _recommended_action
from src.intelligence.verification import INDEPENDENT_GAP_MINUTES
from src.search.normalization import search_blob
from src.models.database import (
    Article,
    Client,
    Entity,
    EntityMention,
    EntityStatus,
    EntityType,
    ClientType,
    ClientWatchlistItem,
    Source,
    SubscriptionPlan,
    User,
    UserRole,
    WatchlistItemType,
)

PASSWORD = "Str0ng-Passw0rd!"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'party.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def party(client):
    session = main.SessionFactory()
    try:
        record = Client(
            name="Party HQ",
            email="partyhq@example.com",
            client_type=ClientType.POLITICAL_PARTY,
            plan=SubscriptionPlan.CAMPAIGN,
            country_code="mk",
            language="mk",
        )
        session.add(record)
        session.flush()
        session.add(User(
            email="party.user@example.com",
            name="Party Desk",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT,
            client_id=record.id,
        ))
        for kind, label, priority in (
            (WatchlistItemType.ENTITY, "Ilir Besnik", 1),
            (WatchlistItemType.OPPONENT, "Dragan Petrov", 2),
            (WatchlistItemType.KEYWORD, "energy plan", 3),
        ):
            session.add(ClientWatchlistItem(
                client_id=record.id,
                item_type=kind,
                label=label,
                value=label,
                priority=priority,
            ))

        sources = []
        for name in ("Telma", "Sitel", "Kanal5"):
            source = Source(
                name=name,
                url=f"https://{name.lower()}-party.test",
                country_code="mk",
                language="mk",
            )
            session.add(source)
            sources.append(source)
        session.flush()

        # Entity mentions are what ingestion produces and what the
        # attacker extraction reads; without them nothing is an attack.
        people = {}
        for name in ("Ilir Besnik", "Dragan Petrov"):
            entity = Entity(
                name=name,
                canonical_name=name,
                entity_type=EntityType.PERSON,
                status=EntityStatus.APPROVED,
                search_text=search_blob(name),
            )
            session.add(entity)
            people[name] = entity
        session.flush()

        # Anchored to the clock, not to the day this was written. Pinned
        # to a literal date, every window below is measured from "now"
        # and the fixture simply ages out of it -- these passed when
        # written and failed nine days later, for no reason in the code.
        now = utc_now()

        def story(source, title, body, when, index, mentions=(), sentiment=-0.4):
            article = Article(
                source_id=source.id,
                title=title,
                url=f"https://news.test/party/{index}",
                content=body,
                search_text=search_blob(title, body),
                published_at=when,
                content_hash=f"party-{index}",
                language="mk",
            )
            session.add(article)
            session.flush()
            for who in mentions:
                session.add(EntityMention(
                    article_id=article.id,
                    entity_id=people[who].id,
                    mention_count=1,
                    sentiment_score=sentiment,
                ))

        # One accusation, three portals, inside the independence gap.
        burst_title = "Petrov accuses Ilir Besnik of corruption in the tender"
        burst_body = "Dragan Petrov accused Ilir Besnik of corruption in the tender."
        for index, (source, minutes) in enumerate(zip(sources, (0, 14, 29))):
            story(source, burst_title, burst_body,
                  now - datetime.timedelta(minutes=minutes), index,
                  mentions=("Ilir Besnik", "Dragan Petrov"))

        # The same headline carried again, days later: genuinely
        # independent pickup, not a burst.
        spread_title = "Questions continue over the tender timetable"
        spread_body = "Reporters pressed the party again over the tender timetable."
        story(sources[0], spread_title, spread_body, now - datetime.timedelta(days=5), 10)
        story(sources[1], spread_title, spread_body, now - datetime.timedelta(days=3), 11)

        # The opponent getting bad press. Nothing to do with the party.
        for index in range(3):
            story(
                sources[index % 3],
                f"Dragan Petrov criticised over his own record ({index})",
                "Commentators criticised Dragan Petrov over his own record.",
                now - datetime.timedelta(days=index + 1),
                20 + index,
                mentions=("Dragan Petrov",),
            )

        # Neutral policy coverage: coverage, not a crisis.
        story(sources[0], "Party publishes its tender rules",
              "The party published its own rules for every tender it runs.",
              now - datetime.timedelta(days=2), 30)
        session.commit()
        return record.id
    finally:
        session.close()


@pytest.fixture(scope="module")
def headers(client, party):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "party.user@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.fixture(scope="module")
def dashboard(client, party, headers):
    response = client.get(
        f"/api/v1/clients/{party}/dashboard?days=30&refresh=true", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()


def risk_for(dashboard, label):
    return next(row for row in dashboard["risk_items"] if row["label"] == label)


def test_an_opponents_bad_press_is_not_the_partys_crisis(dashboard):
    opponent = risk_for(dashboard, "Dragan Petrov")

    assert opponent["item_type"] == "opponent"
    assert opponent["severity"] != "critical"
    assert "legal review" not in opponent["recommended_action"]
    assert "Opponent activity" in opponent["recommended_action"]


def test_the_partys_own_item_still_escalates(dashboard):
    """The opponent rule must not quiet a real allegation."""
    own = risk_for(dashboard, "Ilir Besnik")

    assert own["severity"] in ("high", "critical")
    assert own["attack_count"] > 0


def test_needs_action_counts_only_what_needs_action(dashboard):
    """It counted every watchlist item with any coverage at all."""
    needs_action = dashboard["metrics"]["high_risk_items"]

    assert needs_action < dashboard["metrics"]["risk_items"]
    for row in dashboard["risk_items"]:
        if row["item_type"] == "opponent":
            assert row["severity"] not in ("critical",)
    assert needs_action >= 1


def test_opponent_severity_ignores_sentiment_but_not_the_client(party):
    """The scoring rule itself, away from the seeded data."""
    loud_opponent = _risk_severity(
        article_count=5, source_count=3, negative_count=5,
        attack_count=0, priority=3, item_type="opponent",
    )
    same_numbers_for_the_client = _risk_severity(
        article_count=5, source_count=3, negative_count=5,
        attack_count=0, priority=3, item_type="entity",
    )

    assert same_numbers_for_the_client == "critical"
    assert loud_opponent != "critical"


def test_an_opponent_is_never_told_to_escalate():
    for severity in ("critical", "high", "medium", "low", "none"):
        action = _recommended_action(severity, 4, "opponent")
        assert "legal review" not in action
        assert "response pack" not in action


@pytest.fixture(scope="module")
def briefing(client, party, headers):
    response = client.post(
        f"/api/v1/clients/{party}/party-briefing",
        json={"topic": "tender", "days": 30},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def claims_in(rows):
    return {row.get("claim") or row.get("title") for row in rows}


def test_a_burst_is_not_filed_as_a_verified_fact(briefing):
    burst = "Petrov accuses Ilir Besnik of corruption in the tender"

    assert burst not in claims_in(briefing["verified_facts"])
    assert burst in claims_in(briefing["one_story_claims"])


def test_the_burst_rows_say_why(briefing):
    for row in briefing["one_story_claims"]:
        assert row["validation_status"] == "same_moment"
        assert str(INDEPENDENT_GAP_MINUTES) in row["corroboration_note"]


def test_outlets_days_apart_still_corroborate(briefing):
    """The rule must not reject every multi-outlet story."""
    spread = "Questions continue over the tender timetable"

    assert spread in claims_in(briefing["verified_facts"])


def test_the_single_source_questions_actually_fire(briefing):
    """They read the wrong bucket key and returned [] every time."""
    questions = briefing["press_questions"]["questions"]

    assert any("leans on" in item["question"] for item in questions), questions


def test_the_hardest_question_carries_the_articles_behind_it(briefing):
    """It cited a count of items with an empty evidence list."""
    questions = briefing["press_questions"]["questions"]
    about_us = [
        item for item in questions
        if "coverage about your own party" in item["question"]
    ]

    assert about_us
    assert any(item["evidence"] for item in about_us)


def test_the_room_will_ask_about_the_burst_and_the_answer_is_prepared(briefing):
    questions = briefing["press_questions"]["questions"]
    one_story = [item for item in questions if "one story" in item["question"]]

    assert one_story
    assert one_story[0]["evidence"]
    assert "attribute it" in one_story[0]["how_to_answer"]


class TestNoTabIsOfferedAndThenRefused:
    """A tab in the bar must go where it says.

    A party client clicking "Opposition -- Response and attack
    signals" was sent straight back to the war room by an effect that
    watched for exactly that tab and undid it, while the bar kept
    offering the button. The view behind it is the one every other
    persona reaches and renders fine, and the guard had been there
    since the first commit with no reason recorded.

    Read structurally, because the failure is invisible in the API and
    the frontend has one end-to-end spec.
    """

    import pathlib
    import re

    APP = pathlib.Path("frontend/src/App.tsx")
    WORKSPACES = pathlib.Path("frontend/src/clientWorkspaces.tsx")

    def test_no_effect_resets_the_tab_the_user_just_chose(self):
        import re

        source = self.APP.read_text(encoding="utf-8")
        effects = re.findall(r"useEffect\(\(\) => \{(.*?)\n  \}, \[", source, re.DOTALL)
        offenders = [
            body for body in effects
            if "clientTab ===" in body and "setClientTab(" in body
        ]

        assert not offenders, (
            "an effect undoes a tab the user selected; hide the tab instead:\n"
            + "\n---\n".join(offenders)
        )

    def test_every_tab_a_persona_offers_has_a_view(self):
        import re

        offered = set(re.findall(
            r'\{ id: "(\w+)"(?: as ClientTab)?, label:',
            self.WORKSPACES.read_text(encoding="utf-8"),
        ))
        rendered = set(re.findall(
            r'selectedTab === "(\w+)"',
            self.WORKSPACES.read_text(encoding="utf-8"),
        ))

        assert offered, "the persona tab lists moved"
        assert offered <= rendered, f"tabs with nothing behind them: {offered - rendered}"
