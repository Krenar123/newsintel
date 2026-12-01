# -*- coding: utf-8 -*-
"""Coming back to a conversation you already had.

`chat_conversations` and `chat_messages` have been written since the
chat shipped, and two routes serve them. Neither had a caller. The
conversation id lived in React state, so a reload lost it and the
next question opened a **new** conversation.

The signature is in the demo database, measured 1 December 2026:
twelve stored conversations, eleven of them the same question with
exactly two messages -- one per page load, none reachable again. A
client asking three questions over a week had three orphaned threads
and an empty page each morning.

The server already returns the whole conversation with every answer,
so within one visit the thread was complete. What was missing was
the first read.
"""

import datetime as dt
import pathlib
import re

import pytest

from src.clock import utc_now

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend/src"
PASSWORD = "Str0ng-Passw0rd!"


def _rendered(path: str) -> str:
    body = (FRONTEND / path).read_text(encoding="utf-8")
    body = re.sub(r"/\*.*?\*/", " ", body, flags=re.DOTALL)
    return re.sub(r"^\s*//.*$", " ", body, flags=re.MULTILINE)


def _i18n(language: str) -> str:
    body = (FRONTEND / "i18n.ts").read_text(encoding="utf-8")
    start = body.index(f"const {language}: Dictionary = {{")
    return body[start:body.index("\n};", start)]


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    from fastapi.testclient import TestClient
    from config import settings
    from src.api import main

    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'history.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app, raise_server_exceptions=False) as client:
        yield client
    settings.database_url = original


@pytest.fixture(scope="module")
def account(api):
    from config import settings
    from src.api import main
    from src.models.database import (
        ChatConversation, ChatMessage, Client, ClientType, SubscriptionPlan,
        User, UserRole, get_engine, get_session_factory,
    )

    session = get_session_factory(get_engine(settings.database_url))()
    try:
        watched = Client(
            name="Watched", email="watched@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.PRO, country_code="mk",
        )
        other = Client(
            name="Someone else", email="other@example.com",
            client_type=ClientType.JOURNALIST,
            plan=SubscriptionPlan.PRO, country_code="mk",
        )
        session.add_all([watched, other])
        session.flush()
        press = User(
            email="press@example.com", name="Press officer",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT, client_id=watched.id,
        )
        session.add(press)
        session.flush()
        session.add(User(
            email="stranger@example.com", name="Stranger",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT, client_id=other.id,
        ))
        now = utc_now()
        ids = []
        for index, title in enumerate(("An older question", "The latest question")):
            conversation = ChatConversation(
                client_id=watched.id, created_by_user_id=press.id,
                title=title, mode="auto", is_active=True,
            )
            session.add(conversation)
            session.flush()
            session.add(ChatMessage(
                conversation_id=conversation.id, role="user", content=title,
                citations=[], metadata_json={},
            ))
            session.add(ChatMessage(
                conversation_id=conversation.id, role="assistant",
                content=f"An answer about {title} S1",
                citations=[{"label": "S1", "title": "A source"}],
                metadata_json={},
            ))
            conversation.updated_at = now - (
                dt.timedelta(days=1) if index == 0 else dt.timedelta(minutes=5)
            )
            ids.append(conversation.id)
        session.commit()
        return {"client_id": watched.id, "older": ids[0], "latest": ids[1]}
    finally:
        session.close()


def _headers(api, email="press@example.com"):
    login = api.post("/api/v1/auth/login",
                     json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


class TestTheThreadCanBeReadBack:
    def test_the_list_is_newest_first(self, api, account):
        body = api.get(
            f"/api/v1/clients/{account['client_id']}/chat/conversations",
            headers=_headers(api),
        ).json()
        assert [row["id"] for row in body][0] == account["latest"], (
            "the page resumes the first row, so the order is the behaviour"
        )

    def test_one_conversation_comes_back_whole(self, api, account):
        body = api.get(
            f"/api/v1/clients/{account['client_id']}"
            f"/chat/conversations/{account['latest']}",
            headers=_headers(api),
        ).json()
        assert [turn["role"] for turn in body["messages"]] == ["user", "assistant"]

    def test_a_restored_turn_still_carries_its_sources(self, api, account):
        """The assistant turn says "S1" because that is what was
        written at the time. Without the citations beside it the
        marker points at nothing and clicking it does nothing."""
        body = api.get(
            f"/api/v1/clients/{account['client_id']}"
            f"/chat/conversations/{account['latest']}",
            headers=_headers(api),
        ).json()
        answer = [t for t in body["messages"] if t["role"] == "assistant"][0]
        assert "S1" in answer["content"]
        assert answer["citations"], "the marker has nothing behind it"

    def test_another_client_cannot_read_the_list(self, api, account):
        assert api.get(
            f"/api/v1/clients/{account['client_id']}/chat/conversations",
            headers=_headers(api, "stranger@example.com"),
        ).status_code == 403

    def test_another_client_cannot_open_the_thread(self, api, account):
        assert api.get(
            f"/api/v1/clients/{account['client_id']}"
            f"/chat/conversations/{account['latest']}",
            headers=_headers(api, "stranger@example.com"),
        ).status_code == 403


class TestThePageAsksForIt:
    def test_both_routes_have_callers(self):
        client = _rendered("api.ts")
        assert "/chat/conversations?limit=" in client
        assert "/chat/conversations/${conversationId}" in client

    def test_the_thread_is_restored_on_arrival(self):
        """The call that sets it, not the name.

        `"setRestoredThread" in app` was satisfied by the
        `setRestoredThread(undefined)` inside "new conversation", so
        deleting the line that actually restores anything passed.
        """
        app = _rendered("App.tsx")
        assert "api.clientConversation(" in app
        # Anchored inside the arrival effect. There are two places
        # that restore a thread -- this one and "open an earlier
        # conversation" -- so an unanchored search for the call let
        # the arrival one be deleted while the other kept the test
        # green.
        start = app.index("const resumedFor")
        # Up to the *next* function, which is "open an earlier
        # conversation" -- slicing to startNewClientChat swallowed it
        # and the guard passed on its call instead of this one.
        resume = app[start:app.index("async function openClientConversation", start)]
        assert re.search(r"setRestoredThread\(\s*conversation\.messages", resume), (
            "arriving at the page no longer restores the thread"
        )

    def test_it_resumes_only_before_anything_is_asked(self):
        """Re-running it after a question would drag the thread back
        to whatever the server last stored, mid-conversation."""
        app = _rendered("App.tsx")
        assert "if (clientChatConversationId || clientChatAnswer) return;" in app

    def test_it_resumes_once_per_account(self):
        """The early return, not the variable.

        `"resumedFor" in app` matched its own declaration, so
        deleting the check that uses it passed.
        """
        app = _rendered("App.tsx")
        assert re.search(
            r"if \(resumedFor\.current === activeClientId\)\s*return;", app
        ), "the resume can run more than once for one account"
        assert "resumedFor.current = activeClientId" in app

    def test_a_new_conversation_clears_the_restored_one(self):
        """Otherwise the old turns sit above a thread the client just
        asked to start fresh."""
        app = _rendered("App.tsx")
        start = app.index("function startNewClientChat()")
        body = app[start:app.index("}", app.index("{", start))]
        assert "setRestoredThread(undefined)" in body


class TestWhatTheClientSees:
    def test_the_restored_thread_renders_by_the_same_path(self):
        """Not a second renderer: one history, whichever it came
        from, or the two drift and only one of them gets fixed."""
        dashboard = _rendered("clientDashboard.tsx")
        assert "chatAnswer?.history ?? restoredThread ?? []" in dashboard

    def test_a_restored_thread_shows_its_own_sources(self):
        dashboard = _rendered("clientDashboard.tsx")
        block = dashboard[dashboard.index("const citations ="):]
        block = block[:block.index(";")]
        assert "restoredThread" in block, (
            "after a reload the answer cites a source the page cannot show"
        )

    def test_the_open_thread_is_not_offered_as_an_earlier_one(self):
        dashboard = _rendered("clientDashboard.tsx")
        assert "conversation.id !== openConversationId" in dashboard

    def test_earlier_threads_are_reachable(self):
        dashboard = _rendered("clientDashboard.tsx")
        assert "onOpenConversation(conversation.id)" in dashboard

    @pytest.mark.parametrize("language", ["en", "mk", "sq"])
    def test_the_control_speaks_every_language(self, language):
        block = _i18n(language)
        for key in ("desk.earlier", "desk.turns"):
            assert f'"{key}"' in block, f"{key} missing from {language}"
        if language != "en":
            assert "Earlier questions" not in block
