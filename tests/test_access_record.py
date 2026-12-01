# -*- coding: utf-8 -*-
"""The record of who opened a client's file, and the page that shows it.

Section C keeps `client_data_access` so that "a political account
asking who at your company opened my file should not have to ask a
person". The route has served it since; no page called it, so the
answer stayed in the database.

Measured on the demo account before the page was written: **676
recorded reads, every one the client's own**, four per page load
across five routes. Rendering that as it comes gives a client a page
of themselves, with the read that matters buried -- and past the
500-row cap not returned at all. Hence `scope=others`.

Then the filter itself was wrong in the way SQL is wrong: a row with
no user, which is exactly what a refused attempt by an
unauthenticated caller looks like, compares NULL against
`user_id != me` and is dropped. Of the two reads worth showing, the
first version returned one and silently lost the refused one -- the
case the endpoint's own docstring calls "the whole value of keeping
the record".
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

    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'access.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app, raise_server_exceptions=False) as client:
        yield client
    settings.database_url = original


@pytest.fixture(scope="module")
def account(api):
    """A client with the shape the demo actually had: hundreds of
    their own reads, and the two that matter older than the cap."""
    from config import settings
    from src.api import main
    from src.models.database import (
        Client, ClientDataAccess, ClientType, SubscriptionPlan, User, UserRole,
        get_engine, get_session_factory,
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
        operator = User(
            email="marija@example.com", name="Marija the operator",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.ANALYST,
        )
        stranger = User(
            email="stranger@example.com", name="Stranger",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT, client_id=other.id,
        )
        session.add_all([press, operator, stranger])
        session.flush()

        # Built from now, not pinned: these rows are "when this was
        # read", and a fixture that pins that passes on the day it is
        # written and fails on a day nobody chose.
        now = utc_now()
        for index in range(600):
            session.add(ClientDataAccess(
                client_id=watched.id, user_id=press.id, actor_role="client",
                route="/api/v1/clients/{client_id}/dashboard", method="GET",
                status_code=200, at=now - dt.timedelta(minutes=index),
            ))
        session.add(ClientDataAccess(
            client_id=watched.id, user_id=operator.id, actor_role="analyst",
            route="/api/v1/clients/{client_id}/incidents", method="GET",
            status_code=200, at=now - dt.timedelta(minutes=700),
        ))
        session.add(ClientDataAccess(
            client_id=watched.id, user_id=None, actor_role="client",
            route="/api/v1/clients/{client_id}/dashboard", method="GET",
            status_code=403, at=now - dt.timedelta(minutes=800),
        ))
        session.commit()
        return {"client_id": watched.id}
    finally:
        session.close()


def _headers(api, email):
    login = api.post("/api/v1/auth/login",
                     json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _log(api, account, email="press@example.com", **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return api.get(
        f"/api/v1/clients/{account['client_id']}/access-log?{query}",
        headers=_headers(api, email),
    )


class TestTheReadThatMattersIsReachable:
    def test_everything_drowns_it_without_the_filter(self, api, account):
        """Not a guard on the fix -- a guard on the reason for it.
        If this ever stops being true the page can go back to
        showing the record as it comes."""
        body = _log(api, account, limit=500, scope="all").json()
        staff = [e for e in body["entries"] if e["actor_role"] != "client"]
        assert len(body["entries"]) == 500
        assert staff == [], (
            "the client's own reads no longer bury the staff read; "
            "scope=others may no longer be necessary"
        )

    def test_the_filter_surfaces_it(self, api, account):
        body = _log(api, account, limit=500, scope="others").json()
        routes = {e["route"] for e in body["entries"]}
        assert any("incidents" in route for route in routes), (
            "a staff read older than the cap is still not reachable"
        )

    def test_a_refused_attempt_with_no_account_is_not_dropped(self, api, account):
        """`user_id != me` is not the complement of `user_id == me`
        when user_id is NULL, and a refused attempt has no user."""
        body = _log(api, account, limit=500, scope="others").json()
        refused = [e for e in body["entries"] if e["status_code"] == 403]
        assert refused, (
            "the refused attempt was filtered out by a NULL comparison -- "
            "the one row the record exists to show"
        )

    def test_the_two_totals_are_reported_separately(self, api, account):
        body = _log(api, account, limit=10, scope="others").json()
        assert body["own_total"] >= 600
        assert body["others_total"] == 2
        assert body["total"] == body["own_total"] + body["others_total"]

    def test_the_counts_do_not_depend_on_the_scope(self, api, account):
        """A page asking for `others` still has to be able to say how
        many of the client's own reads there were."""
        narrow = _log(api, account, limit=1, scope="others").json()
        wide = _log(api, account, limit=1, scope="all").json()
        assert narrow["others_total"] == wide["others_total"]


class TestItIsStillTheirRecordAlone:
    def test_another_client_is_refused(self, api, account):
        assert _log(api, account, email="stranger@example.com",
                    scope="others").status_code == 403

    def test_it_needs_a_token(self, api, account):
        assert api.get(
            f"/api/v1/clients/{account['client_id']}/access-log"
        ).status_code in (401, 403)

    def test_an_unknown_scope_is_refused_rather_than_ignored(self, api, account):
        """Silently falling back to `all` would hand the page the
        flood it asked not to have."""
        assert _log(api, account, scope="everything").status_code == 422


class TestThePageExistsAndIsReachable:
    def test_it_is_in_the_client_navigation(self):
        app = _rendered("App.tsx")
        assert '{ id: "access"' in app
        assert re.search(r'"cases",\s*"access"', app), (
            "the page is not in the list a client's nav is built from"
        )

    def test_it_is_rendered_and_gated_like_every_other_page(self):
        app = _rendered("App.tsx")
        assert 'from "./accessRecord"' in app
        assert re.search(r"<AccessRecord[\s/>]", app)
        assert 'canSeeView("access")' in app, (
            "the query runs for somebody whose nav does not offer the page"
        )

    def test_the_page_asks_for_the_filtered_scope(self):
        client = _rendered("api.ts")
        assert "scope=others" in client, (
            "the page asks for everything and renders the client watching "
            "themselves"
        )


class TestItReadsAsSomethingAPersonWrote:
    #: Every route a client's own reads actually produce, measured
    #: from `client_data_access` on the demo account.
    ROUTES = [
        ("/dashboard", "access.route.dashboard"),
        ("/chat", "access.route.chat"),
        ("/briefs", "access.route.brief"),
        ("/incidents", "access.route.incidents"),
        ("/saved-briefings", "access.route.briefings"),
        ("/watchlist", "access.route.watchlist"),
        ("/access-log", "access.route.accessLog"),
    ]

    @pytest.mark.parametrize("tail,key", ROUTES)
    def test_every_route_a_client_meets_has_words(self, tail, key):
        """Both halves, and no `or` between them: the branch that
        recognises the route, and the phrase it maps to."""
        body = _rendered("accessRecord.tsx")
        assert f'startsWith("{tail}")' in body or f'tail === ""' in body, (
            f"{tail} is not recognised and would fall through to the "
            "generic phrase"
        )
        assert f't("{key}")' in body, f"{tail} maps to no wording"

    def test_an_unrecognised_route_still_appears(self):
        """A read nobody has words for is still a read the client is
        entitled to see."""
        body = _rendered("accessRecord.tsx")
        assert 't("access.route.other")' in body

    def test_the_raw_template_is_never_rendered(self):
        body = _rendered("accessRecord.tsx")
        assert "{entry.route}" not in body, (
            "the stored route template is printed to the client"
        )

    @pytest.mark.parametrize("language", ["en", "mk", "sq"])
    def test_the_page_speaks_every_language(self, language):
        block = _i18n(language)
        for key in ("access.title", "access.intro", "access.none",
                    "access.failed", "access.note", "access.you",
                    "access.route.dashboard", "nav.access"):
            assert f'"{key}"' in block, f"{key} missing from {language}"
        if language != "en":
            assert "Who opened your file" not in block

    def test_a_failed_read_does_not_read_as_nobody_looked(self):
        """The most reassuring possible way to be wrong."""
        body = _rendered("accessRecord.tsx")
        assert 't("access.failed")' in body
        assert 't("access.none")' in body
