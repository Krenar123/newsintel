"""Walking a reporter's desk, as a reporter would.

A newsroom is not defending a reputation. It is deciding whether a
story stands up. Three things got that wrong:

The Signals tab told a journalist researching a politician to
"prepare response pack now; preserve evidence and escalate for legal
review" -- about their own subject, on coverage with zero attack
signals. That sentence is written for someone who has been accused,
and it was the only sentence the code had. The same string reached
diaspora readers.

"What needs independent verification?" -- the most journalist-shaped
question in the workspace's own prompt list -- fell through to a
generic retrieval answer, while the verification desk panel on the
same screen had already computed "2 of 4 stories rest on a single
outlet, start with Leaked memo claim".

And the source answer opened "Reporter Desk is mentioned in 12
matched articles", naming the newsroom's own account as the subject
of coverage that never mentions it.
"""

import datetime

import pytest
from fastapi.testclient import TestClient

from config import settings
from src import phrasebook
from src.clock import utc_now
from src.api import main
from src.api.main import _client_chat_mode, _recommended_action
from src.search.normalization import search_blob
from src.models.database import (
    Article,
    Client,
    ClientType,
    ClientWatchlistItem,
    Entity,
    EntityMention,
    EntityStatus,
    EntityType,
    Source,
    StoryCluster,
    StoryClusterArticle,
    SubscriptionPlan,
    User,
    UserRole,
    WatchlistItemType,
)

PASSWORD = "Str0ng-Passw0rd!"

DEFENCE_PHRASES = ("response pack", "legal review", "rebuttal")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'desk.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def desk(client):
    """A reporter tracking one politician, with three story clusters:
    one outlet alone, four inside the hour, and one followed up later."""
    session = main.SessionFactory()
    try:
        record = Client(
            name="Reporter Desk",
            email="desk@example.com",
            client_type=ClientType.JOURNALIST,
            plan=SubscriptionPlan.PRO,
            country_code="mk",
            language="mk",
        )
        session.add(record)
        session.flush()
        session.add(User(
            email="reporter.user@example.com",
            name="Reporter",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT,
            client_id=record.id,
        ))
        subject = Entity(
            name="Ilir Besnik",
            canonical_name="Ilir Besnik",
            entity_type=EntityType.PERSON,
            status=EntityStatus.APPROVED,
            search_text=search_blob("Ilir Besnik"),
        )
        session.add(subject)
        session.flush()
        session.add(ClientWatchlistItem(
            client_id=record.id,
            item_type=WatchlistItemType.ENTITY,
            label="Ilir Besnik",
            value="Ilir Besnik",
            entity_id=subject.id,
            priority=1,
        ))

        sources = {}
        for name, score, kind in (
            ("Telma", 0.85, "news"),
            ("Sitel", 0.80, "news"),
            ("Portal A", 0.30, "news"),
        ):
            source = Source(
                name=name,
                url=f"https://{name.lower().replace(' ', '')}-desk.test",
                country_code="mk",
                language="mk",
                source_type=kind,
                reliability_score=score,
            )
            session.add(source)
            session.flush()
            sources[name] = source

        counter = [0]
        # Relative to now, not a date written into the file. Pinned to
        # 30 October 2026, these three clusters sat inside the
        # dashboard's thirty-day window while the file was being
        # written and fell out of it on the morning of 29 November,
        # four hours after a release gate had reported the suite green.
        # A test that passes until a date is a test that stops checking
        # without anybody deciding it should.
        first = utc_now() - datetime.timedelta(days=3)

        def cluster(title, placements, status):
            record_cluster = StoryCluster(
                country_code="mk",
                title=title,
                canonical_key=title.lower().replace(" ", "-"),
                status=status,
                article_count=len(placements),
                source_count=len({name for name, _ in placements}),
                average_reliability=0.6,
                first_published_at=first,
                last_published_at=first + datetime.timedelta(
                    minutes=max(minutes for _, minutes in placements)
                ),
                summary=f"{title}.",
            )
            session.add(record_cluster)
            session.flush()
            for name, minutes in placements:
                counter[0] += 1
                when = first + datetime.timedelta(minutes=minutes)
                body = f"Ilir Besnik is named in reporting about {title}. " * 8
                article = Article(
                    source_id=sources[name].id,
                    url=f"https://news.test/desk/{counter[0]}",
                    title=f"{title} - {name}",
                    content=body,
                    search_text=search_blob(f"{title} Ilir Besnik", body),
                    published_at=when,
                    content_hash=f"desk-{counter[0]}",
                    language="mk",
                )
                session.add(article)
                session.flush()
                session.add(EntityMention(
                    article_id=article.id, entity_id=subject.id, mention_count=2,
                ))
                session.add(StoryClusterArticle(
                    cluster_id=record_cluster.id,
                    article_id=article.id,
                    source_id=sources[name].id,
                ))

        cluster("Leaked memo claim", [("Portal A", 0)], "single_source")
        cluster("Resignation report", [("Telma", 0), ("Sitel", 12)], "multi_source")
        cluster("Budget dispute", [("Telma", 0), ("Sitel", 200)], "validated")
        session.commit()
        return record.id
    finally:
        session.close()


@pytest.fixture(scope="module")
def headers(client, desk):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "reporter.user@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def ask(client, desk, headers, question):
    response = client.post(
        f"/api/v1/clients/{desk}/chat", json={"question": question}, headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_a_reporter_is_not_told_to_lawyer_up_about_their_subject(
    client, desk, headers
):
    dashboard = client.get(
        f"/api/v1/clients/{desk}/dashboard?days=30&refresh=true", headers=headers
    ).json()
    actions = [row["recommended_action"] for row in dashboard["risk_items"]]

    assert actions
    for action in actions:
        for phrase in DEFENCE_PHRASES:
            assert phrase not in action.lower(), action


def test_the_research_advice_tells_them_what_to_do_instead(client, desk, headers):
    """Research advice, not defence advice.

    This used to look for the English words "read", "check", "source
    trail" or "watch" in the sentence. The desk client's language is
    `mk`, so once the advice was translated it read "Вреди да се
    следи..." and the test failed on a product that had got *more*
    correct. What it is actually asserting is which table the sentence
    came from, so it asserts that.
    """
    dashboard = client.get(
        f"/api/v1/clients/{desk}/dashboard?days=30", headers=headers
    ).json()
    top = dashboard["risk_items"][0]

    assert top["recommended_action"] == phrasebook.by_severity(
        "action.research", top["severity"], "mk",
    ), top["recommended_action"]


@pytest.mark.parametrize("client_type", ["journalist", "media_analyst", "diaspora"])
def test_no_non_defence_persona_gets_defence_advice(client_type):
    for severity in ("critical", "high", "medium", "low", "none"):
        action = _recommended_action(severity, 3, "entity", client_type)
        for phrase in DEFENCE_PHRASES:
            assert phrase not in action.lower(), (client_type, severity, action)


@pytest.mark.parametrize("client_type", ["political_figure", "political_party", "pr_agency"])
def test_defence_personas_keep_their_advice(client_type):
    """The persona split must not quiet a client who really is accused."""
    action = _recommended_action("critical", 3, "entity", client_type)

    assert "response pack" in action.lower()


def test_the_verification_question_is_routed_to_the_desk():
    assert _client_chat_mode("What needs independent verification?", "auto") == "verification"
    assert _client_chat_mode("Has this been confirmed anywhere else?", "auto") == "verification"


def test_the_verification_question_answers_from_the_desk(client, desk, headers):
    answer = ask(client, desk, headers, "What needs independent verification?")

    assert answer["mode"] == "verification"
    assert "Leaked memo claim" in answer["answer"]
    assert "Portal A" in answer["answer"]


def test_the_desk_answer_matches_the_desk_panel(client, desk, headers):
    """Two screens, one computation."""
    panel = client.get(
        f"/api/v1/clients/{desk}/verification?days=30", headers=headers
    ).json()
    answer = ask(client, desk, headers, "What needs independent verification?")

    assert panel["headline"] in answer["answer"]


def test_the_source_answer_does_not_claim_the_account_is_in_the_news(
    client, desk, headers
):
    answer = ask(client, desk, headers, "Which sources reported this?")

    assert "Reporter Desk is mentioned" not in answer["answer"]
    assert "watchlist matched" in answer["answer"]


class TestTheChatIsNotAWayRoundTheDeskGate:
    """The desk endpoint is for clients who publish their own work."""

    @pytest.fixture(scope="class")
    def figure(self, client):
        session = main.SessionFactory()
        try:
            record = Client(
                name="Gated Figure",
                email="gated@example.com",
                client_type=ClientType.POLITICAL_FIGURE,
                plan=SubscriptionPlan.PRO,
                country_code="mk",
                language="mk",
            )
            session.add(record)
            session.flush()
            session.add(User(
                email="gated.user@example.com",
                name="Gated",
                password_hash=main._hash_password(PASSWORD),
                role=UserRole.CLIENT,
                client_id=record.id,
            ))
            session.add(ClientWatchlistItem(
                client_id=record.id,
                item_type=WatchlistItemType.KEYWORD,
                label="Ilir Besnik",
                value="Ilir Besnik",
            ))
            session.commit()
            return record.id
        finally:
            session.close()

    @pytest.fixture(scope="class")
    def figure_headers(self, client, figure):
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "gated.user@example.com", "password": PASSWORD},
        )
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    def test_the_endpoint_refuses(self, client, figure, figure_headers):
        response = client.get(
            f"/api/v1/clients/{figure}/verification?days=30", headers=figure_headers
        )
        assert response.status_code == 400

    def test_and_so_does_the_chat(self, client, figure, figure_headers):
        response = client.post(
            f"/api/v1/clients/{figure}/chat",
            json={"question": "What needs independent verification?"},
            headers=figure_headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["mode"] != "verification"


# The verification desk's "Published together" line was rendered by the
# journalist persona workspace, deleted on 27 November 2026 with the other
# four (docs/PRODUCT_DIRECTION.md section 1). It printed one outlet's name
# under a row it had just called single-source, because same_moment_sources
# always contains the first outlet; if that panel is ever rebuilt, the guard
# is `same_moment_sources.length > 1`.
