"""The four questions the workspace offers must all get answers.

Each client workspace prints its own suggested questions as buttons.
Clicking them, as a client would, two of the figure's four were
broken: "Which portals are spreading this?" abstained and replied
that no stored coverage matched -- beside a panel counting ten
mentions -- and "What can I safely say in response?" raised an
UnboundLocalError and returned a 500 for any client whose coverage
had not produced a risk item.

Both came from gates that the product's own copy failed: a mode
router testing for "respond" against the word "response", and a
scope-expansion test asking whether the question contained the word
"me". A question asked inside a client's workspace is about that
client; when the candidate pool is already only their articles,
widening the query with their watchlist reaches nothing else.

These run the real endpoint for every offered prompt, so a prompt
added to the UI without a route that answers it fails here.
"""

import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.clock import utc_now
from src.api import main
from src.api.main import _client_chat_answer, _client_chat_mode
from src.search.normalization import search_blob
from src.models.database import (
    Article,
    Client,
    ClientType,
    ClientWatchlistItem,
    Source,
    SubscriptionPlan,
    User,
    UserRole,
    WatchlistItemType,
)

PASSWORD = "Str0ng-Passw0rd!"

def _offered_prompts() -> list[str]:
    """The starter questions the client screen actually offers.

    Read out of the component rather than restated here, because the
    failure this module is about was prompts the product offers and
    cannot answer. Two of them are templates built from the client's
    own watchlist, so the placeholder is filled with a label of the
    shape a real one has.
    """
    import pathlib
    import re

    source = pathlib.Path("frontend/src/clientDashboard.tsx").read_text(encoding="utf-8")
    body = source[source.index("function starterQuestions("):]
    body = body[:body.index("\nexport function")]
    literals = re.findall(r'[`"]([^`"]*\?)[`"]', body)
    assert literals, "the starter-question list moved out of starterQuestions"
    return [
        re.sub(r"\$\{[^}]+\}", "personal attack signals", literal)
        for literal in literals
    ]


FIGURE_PROMPTS = _offered_prompts()

NOT_FOUND_MARKERS = (
    "did not find stored coverage",
    "no matching news article",
)


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'prompts.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def account(client):
    session = main.SessionFactory()
    try:
        record = Client(
            name="Prompted Figure",
            email="prompted@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.PRO,
            country_code="mk",
            language="mk",
        )
        session.add(record)
        session.flush()
        session.add(User(
            email="prompted.user@example.com",
            name="Prompted User",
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
        sources = []
        for name in ("Telma", "Sitel", "Kanal5"):
            source = Source(
                name=name,
                url=f"https://{name.lower()}-prompts.test",
                country_code="mk",
                language="mk",
            )
            session.add(source)
            sources.append(source)
        session.flush()
        # On the clock: the chat asks for a window measured from
        # now, so a pinned fixture ages out of it.
        now = utc_now()
        for index in range(6):
            title = f"Opponent accused Ilir Besnik of corruption ({index})"
            body = "An opponent accused Ilir Besnik of corruption in the tender."
            session.add(Article(
                source_id=sources[index % len(sources)].id,
                title=title,
                url=f"https://news.test/prompted/{index}",
                content=body,
                search_text=search_blob(title, body),
                published_at=now - datetime.timedelta(days=index),
                content_hash=f"prompted-{index}",
                language="mk",
            ))
        session.commit()
        return record.id
    finally:
        session.close()


@pytest.fixture(scope="module")
def headers(client, account):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "prompted.user@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.mark.parametrize("question", FIGURE_PROMPTS)
def test_every_offered_prompt_answers_from_the_clients_own_coverage(
    client, account, headers, question
):
    response = client.post(
        f"/api/v1/clients/{account}/chat",
        json={"question": question},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    answer = response.json()["answer"]
    assert answer
    for marker in NOT_FOUND_MARKERS:
        assert marker not in answer, f"{question!r} found nothing: {answer}"


def test_the_response_prompt_is_routed_to_response_help():
    """"respond" is not a substring of "response"."""
    assert _client_chat_mode("What can I safely say in response?", "auto") == "response_help"


def test_response_help_survives_a_client_with_no_risk_item():
    """It raised UnboundLocalError, which the endpoint returns as a 500."""
    class StubSource:
        name = "Telma"

    class StubArticle:
        id = 1
        title = "A neutral mention"
        source = StubSource()
        published_at = datetime.datetime(2026, 10, 30)
        fetched_at = None
        ingested_at = None
        summaries = []
        content = "A neutral mention of the client."

    class StubClient:
        name = "Quiet Figure"

    answer = _client_chat_answer(
        client=StubClient(),
        question="What can I safely say in response?",
        mode="response_help",
        articles=[StubArticle()],
        risk_items=[],
        source_counts=[{"source_name": "Telma", "article_count": 1}],
        matched_entities=[],
        citations=[],
        legal_context=[],
    )
    assert "urgent response item" in answer


def test_the_attack_answer_says_what_happened_rather_than_counting(
    client, account, headers
):
    """It replied "I found 1 risk item(s)... with 6 articles across 3
    sources" -- every number already on the screen, and none of them
    the question that was asked."""
    response = client.post(
        f"/api/v1/clients/{account}/chat",
        json={"question": "Who is criticizing me and why?"},
        headers=headers,
    )
    answer = response.json()["answer"]

    assert "risk item(s)" not in answer
    assert "Ilir Besnik" in answer
    # Named an outlet, so the client can check it.
    assert any(name in answer for name in ("Telma", "Sitel", "Kanal5"))


def test_every_offered_prompt_is_one_this_module_exercises():
    """A starter added to the screen without a route that answers it
    has to fail here rather than in front of a client."""
    assert FIGURE_PROMPTS, "no starter questions were found in the component"
    assert all(prompt.endswith("?") for prompt in FIGURE_PROMPTS)
    # The chips are rendered from exactly this function, so a question
    # added anywhere else in the component is not offered.
    source = Path("frontend/src/clientDashboard.tsx").read_text(encoding="utf-8")
    assert "const starters = starterQuestions(dash);" in source
    assert "{starters.map((question) => (" in source
