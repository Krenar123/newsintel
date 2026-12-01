# -*- coding: utf-8 -*-
"""The findings an alert produced, and whether anyone can reach them.

The server has written `alert_notifications` since the alert engine
shipped and serves them at three routes. On 1 December 2026 the string
"notification" appeared **zero times** under `frontend/src`: a rule
fired, a row was written, and the client was shown their rule list.

Probing the three routes as a client before writing the screen turned
up why it could not simply be drawn. The unread listing had been
widened to cover alerts an operator sets up from inside a client's
workspace -- that fix is commented in `main.py` -- and the other two
routes still asked whether the caller's own address had created the
alert. Measured: unread returned the row with 200, the history
answered 403, and marking it read answered 403. A badge the client
could see and could never clear.

The other half is arithmetic. `articles_matched` is how many matched;
`payload["articles"]` is a sample the engine kept. Printing the sample
length as the finding under-reports the thing the client is paying to
be told, which is the same defect class as a cap reported as a count.
"""

import datetime as dt
import pathlib
import re

import pytest

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend/src"


def _i18n(language: str) -> str:
    """One language's block of `frontend/src/i18n.ts`.

    The screen's words live here rather than in the component, so
    `tests/test_translations.py` polices them in all three languages
    at once. A guard looking for English in the .tsx would pass while
    a Macedonian client read an English panel -- which is how this
    screen shipped its first draft.
    """
    body = (FRONTEND / "i18n.ts").read_text(encoding="utf-8")
    start = body.index(f"const {language}: Dictionary = {{")
    return body[start:body.index("\n};", start)]


def _rendered(path: str, *, start: str | None = None) -> str:
    """A component's source with its comments stripped.

    A comment is not something a client can read, and a guard that
    matches one is measuring the developer's intentions.
    """
    body = (FRONTEND / path).read_text(encoding="utf-8")
    if start:
        body = body[body.index(start):]
    body = re.sub(r"/\*.*?\*/", " ", body, flags=re.DOTALL)
    body = re.sub(r"^\s*//.*$", " ", body, flags=re.MULTILINE)
    return body


# ---------------------------------------------------------------------------
# What a client may do with a finding from an alert somebody else created
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def api(tmp_path_factory):
    from fastapi.testclient import TestClient
    from config import settings
    from src.api import main

    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'notifications.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app, raise_server_exceptions=False) as client:
        yield client
    settings.database_url = original


@pytest.fixture(scope="module")
def account(api):
    """A client, an alert an *operator* created for them, one finding."""
    from config import settings
    from src.api import main
    from src.models.database import (
        Client, ClientType, SubscriptionPlan, User, UserRole,
        get_engine, get_session_factory,
    )
    from src.processing.alerts import (
        Alert, AlertType, AlertChannel, AlertNotification,
    )

    session = get_session_factory(get_engine(settings.database_url))()
    try:
        watched = Client(
            name="Watched account", email="watched@example.com",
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
        session.add(User(
            email="press.officer@example.com", name="Press officer",
            password_hash=main._hash_password("Str0ng-Passw0rd!"),
            role=UserRole.CLIENT, client_id=watched.id,
        ))
        session.add(User(
            email="stranger@example.com", name="Stranger",
            password_hash=main._hash_password("Str0ng-Passw0rd!"),
            role=UserRole.CLIENT, client_id=other.id,
        ))
        alert = Alert(
            name="Attacks naming the principal",
            # Not the client's address. An operator set this up.
            user_email="operator@example.com",
            alert_type=AlertType.KEYWORD, channel=AlertChannel.IN_APP,
            criteria={"keywords": ["оставка"], "client_id": watched.id},
            country_code="mk",
        )
        session.add(alert)
        session.flush()
        note = AlertNotification(
            alert_id=alert.id, channel=AlertChannel.IN_APP,
            articles_matched=12, delivered=True, is_read=False,
            sent_at=dt.datetime(2026, 12, 1, 9, 0),
            payload={"message": "Matched", "articles": [
                {"id": 1, "title": "Прва", "url": "https://a.example/1",
                 "source": "Sloboden Pechat", "reason": "keyword"},
            ]},
        )
        session.add(note)
        session.commit()
        return {"alert_id": alert.id, "notification_id": note.id}
    finally:
        session.close()


def _headers(api, email):
    login = api.post("/api/v1/auth/login", json={
        "email": email, "password": "Str0ng-Passw0rd!",
    })
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


class TestTheClientCanReachTheirOwnFindings:
    def test_the_unread_list_carries_it(self, api, account):
        response = api.get(
            "/api/v1/notifications/unread?user_email=press.officer@example.com",
            headers=_headers(api, "press.officer@example.com"),
        )
        assert response.status_code == 200, response.text
        assert len(response.json()) == 1

    def test_the_history_opens(self, api, account):
        """403 before. The rule is theirs; an operator typed it in."""
        response = api.get(
            f"/api/v1/alerts/{account['alert_id']}/notifications",
            headers=_headers(api, "press.officer@example.com"),
        )
        assert response.status_code == 200, response.text
        assert response.json()[0]["articles_matched"] == 12

    def test_it_can_be_marked_read_and_leaves_the_list(self, api, account):
        """403 before: a badge the client could see and never clear."""
        headers = _headers(api, "press.officer@example.com")
        marked = api.post(
            f"/api/v1/notifications/{account['notification_id']}/read",
            headers=headers,
        )
        assert marked.status_code == 200, marked.text
        after = api.get(
            "/api/v1/notifications/unread?user_email=press.officer@example.com",
            headers=headers,
        )
        assert after.json() == []


class TestItDidNotOpenUpToEveryone:
    def test_another_client_cannot_read_the_history(self, api, account):
        response = api.get(
            f"/api/v1/alerts/{account['alert_id']}/notifications",
            headers=_headers(api, "stranger@example.com"),
        )
        assert response.status_code == 403, response.text

    def test_another_client_cannot_mark_it_read(self, api, account):
        response = api.post(
            f"/api/v1/notifications/{account['notification_id']}/read",
            headers=_headers(api, "stranger@example.com"),
        )
        assert response.status_code == 403, response.text

    def test_another_client_cannot_ask_for_someone_elses_unread(self, api, account):
        response = api.get(
            "/api/v1/notifications/unread?user_email=press.officer@example.com",
            headers=_headers(api, "stranger@example.com"),
        )
        assert response.status_code == 403, response.text


# ---------------------------------------------------------------------------
# What the screen shows
# ---------------------------------------------------------------------------

class TestTheScreenExistsAndIsReached:
    def test_the_alerts_page_renders_the_unread_panel(self):
        """Imported, named, and inside the view the client opens.

        An earlier version of this asserted `"<UnreadNotifications" in
        app`, which a component renamed to `UnreadNotificationsXX`
        satisfies, and which a render left in dead code also
        satisfies. It is anchored to the alerts branch now.
        """
        app = _rendered("App.tsx")
        assert re.search(
            r'import \{[^}]*\bUnreadNotifications\b[^}]*\} from "\./notifications"',
            app,
        ), "the screen is not imported by name"
        alerts_view = app[app.index('view === "alerts"'):]
        alerts_view = alerts_view[:alerts_view.index('view === "cases"')]
        assert re.search(r"<UnreadNotifications[\s/>]", alerts_view), (
            "the unread panel is not rendered on the page the client opens"
        )
        assert re.search(r"<AlertHistory[\s/>]", alerts_view), (
            "no rule shows what it found"
        )

    def test_the_client_is_told_what_the_panel_is(self):
        assert '"found.title"' in _i18n("en")
        assert 't("found.title")' in _rendered("notifications.tsx")

    @pytest.mark.parametrize("language", ["mk", "sq"])
    def test_the_panel_speaks_the_client_language(self, language):
        """A Macedonian client opened a Macedonian dashboard with one
        English panel on it. Found by the browser test, not by this
        file -- the first draft hard-coded the strings."""
        block = _i18n(language)
        assert '"found.title"' in block
        assert "What your alerts found" not in block

    def test_all_three_routes_are_called(self):
        api_client = _rendered("api.ts")
        for route in (
            "/api/v1/notifications/unread",
            "/notifications/${notificationId}/read",
            "/api/v1/alerts/${alertId}/notifications",
        ):
            assert route in api_client, f"{route} has no caller"


class TestTheCountIsTheMatchNotTheSample:
    """`matchSentence` is the one place the two numbers meet.

    An earlier draft of this file restated the rule in Python and
    asserted its own restatement, which passes whatever the component
    does. These read the component.
    """

    def _sentence_body(self) -> str:
        body = _rendered("notifications.tsx", start="export function matchSentence")
        return body[:body.index("\n}")]

    def test_the_headline_number_is_the_matched_count(self):
        body = self._sentence_body()
        assert "notification.articles_matched" in body, (
            "the headline number is not the matched count"
        )

    def test_the_sample_is_named_as_a_sample(self):
        body = self._sentence_body()
        assert 't("found.matchedSample"' in body, (
            "a partial list is printed without saying it is partial"
        )
        # It must pass the *shown* count, not the matched one --
        # "12 articles matched; the 12 below are a sample" is the same
        # lie wearing the right words.
        call = body[body.index('t("found.matchedSample"'):]
        call = call[:call.index(")")]
        assert "count: matched" in call and "shown" in call
        for language in ("en", "mk", "sq"):
            phrase = _i18n(language)
            assert '"found.matchedSample"' in phrase
            assert "{shown}" in phrase[phrase.index('"found.matchedSample"'):][:400], (
                f"the {language} sample clause does not quote the shown count"
            )

    def test_the_sample_clause_is_conditional(self):
        body = self._sentence_body()
        assert "shown < matched" in body, (
            "a complete list would be described as a sample"
        )

    def test_a_single_article_is_not_called_articles(self):
        """Through Intl.PluralRules, not `n === 1`.

        Macedonian puts 21 in the same category as 1, so an English
        rule would print the wrong noun on a perfectly ordinary
        number. `translate` already does this; the guard is that the
        sentence goes through it with a count.
        """
        body = self._sentence_body()
        assert "count: matched" in body
        for language in ("en", "mk", "sq"):
            block = _i18n(language)
            entry = block[block.index('"found.matched"'):][:300]
            assert '"one"' in entry and '"other"' in entry, (
                f"{language} has no plural forms for the match sentence"
            )

    def test_nothing_matched_says_so_rather_than_printing_zero(self):
        body = self._sentence_body()
        assert "if (!matched)" in body
        assert 't("found.nothingRecorded")' in body
        assert '"found.nothingRecorded"' in _i18n("en")


class TestARuleIsLegibleToThePersonItWatchesFor:
    def test_the_criteria_are_not_printed_as_json(self):
        cards = _rendered("cards.tsx")
        assert "JSON.stringify(alert.criteria)" not in cards, (
            "the client's own Alerts page shows the rule as raw JSON"
        )
        assert "criteriaSentence(alert.criteria, t)" in cards

    def test_the_internal_client_id_is_not_shown(self):
        from_cards = _rendered("cards.tsx", start="export function criteriaSentence")
        body = from_cards[:from_cards.index("\n}")]
        assert '"client_id"' in body, (
            "client_id is plumbing and must be named in the skip list, "
            "or it will be printed to the client as a condition"
        )


class TestThreeStatesNotTwo:
    def test_a_failed_check_does_not_read_as_nothing_found(self):
        body = _rendered("notifications.tsx")
        assert 't("found.failed")' in body, (
            "an error renders the empty state, which tells a client "
            "nothing has fired when the truth is nobody asked"
        )
        assert 't("found.none")' in body
        for language in ("en", "mk", "sq"):
            block = _i18n(language)
            assert '"found.failed"' in block and '"found.none"' in block
