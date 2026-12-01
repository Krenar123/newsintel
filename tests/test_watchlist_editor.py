# -*- coding: utf-8 -*-
"""A client changing what is watched for them, after the first day.

Section E has the person signing up pick what to follow, and the two
routes were opened to a client's own token on 29 November 2026 so
that onboarding could finish without an operator. Then the only form
that calls them stayed in the staff console, so from the second day
on a client wanting to add a name had to ask somebody to type it.
The server was ready; the page was not.

The refusal at the cap matters as much as the adding. A client who
clicks and sees nothing happen learns nothing; the 402 carries what
is used and what the limit is, and the page has to say it.
"""

import pathlib
import re

import pytest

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

    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'watch.db'}"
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
        Client, ClientEntitlement, ClientType, Entity, EntityStatus,
        EntityType, SubscriptionPlan, User, UserRole,
        get_engine, get_session_factory,
    )
    from src.search.normalization import search_blob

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
        session.add(User(
            email="press@example.com", name="Press officer",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT, client_id=watched.id,
        ))
        session.add(User(
            email="stranger@example.com", name="Stranger",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT, client_id=other.id,
        ))
        names = []
        for name in ("Ана Петровска", "Граѓански Фронт", "Дарко Јанкулоски"):
            entity = Entity(
                name=name, canonical_name=name.lower(),
                entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
                search_text=search_blob(name, ""),
            )
            session.add(entity)
            session.flush()
            names.append(entity.id)
        # Two allowed, so the third add is refused.
        session.add(ClientEntitlement(
            client_id=watched.id, feature="watchlist_items", quantity=2,
            granted_by="test", note="at the cap",
        ))
        session.commit()
        return {"client_id": watched.id, "entities": names}
    finally:
        session.close()


def _headers(api, email="press@example.com"):
    login = api.post("/api/v1/auth/login",
                     json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _add(api, account, entity_id, email="press@example.com"):
    return api.post(
        f"/api/v1/clients/{account['client_id']}/watchlist",
        headers=_headers(api, email),
        json={
            "item_type": "entity", "label": f"Entity {entity_id}",
            "value": f"Entity {entity_id}", "entity_id": entity_id,
            "priority": 1,
        },
    )


class TestTheClientCanChangeTheirOwnList:
    def test_they_can_add(self, api, account):
        assert _add(api, account, account["entities"][0]).status_code == 200

    def test_they_can_read_it_back(self, api, account):
        body = api.get(
            f"/api/v1/clients/{account['client_id']}/watchlist",
            headers=_headers(api),
        )
        assert body.status_code == 200
        assert len(body.json()) >= 1

    def test_they_can_remove(self, api, account):
        listed = api.get(
            f"/api/v1/clients/{account['client_id']}/watchlist",
            headers=_headers(api),
        ).json()
        item_id = listed[0]["id"]
        gone = api.delete(
            f"/api/v1/clients/{account['client_id']}/watchlist/{item_id}",
            headers=_headers(api),
        )
        assert gone.status_code == 200
        after = api.get(
            f"/api/v1/clients/{account['client_id']}/watchlist",
            headers=_headers(api),
        ).json()
        assert item_id not in [row["id"] for row in after]


class TestTheCapIsExplained:
    def test_the_refusal_says_what_is_used_and_what_the_limit_is(
        self, api, account
    ):
        for entity_id in account["entities"][:2]:
            _add(api, account, entity_id)
        refused = _add(api, account, account["entities"][2])

        assert refused.status_code == 402, refused.text
        detail = refused.json()["detail"]
        assert detail["used"] == 2
        assert detail["limit"] == 2
        assert detail["feature"] == "watchlist_items"

    def test_the_sentence_is_true_of_the_feature_it_refuses(self, api, account):
        """One template is shared by every stock feature, and it was
        written for the watchlist: "You are following {used} {label}"
        rendered "You are following 7 things you follow" and "You are
        following 7 saved cases". A stutter and a wrong verb, in the
        one sentence a client reads at the moment they are stopped."""
        refused = _add(api, account, account["entities"][2])
        message = refused.json()["detail"]["message"]
        assert "You are following" not in message
        assert message.startswith("You have ")

    @pytest.mark.parametrize("feature", ["watchlist_items", "incidents", "facebook_pages"])
    def test_every_stock_feature_reads_as_english(self, feature):
        """Calls the real sentence.

        An earlier version of this built the sentence itself and
        asserted on its own construction, which passes whatever the
        product says. `at_limit_message` exists so this can read the
        thing the client reads.
        """
        from src.billing import entitlements

        message = entitlements.at_limit_message(
            entitlements.FEATURES[feature], 7, 7,
        )
        assert "You are following" not in message, message
        assert message.startswith("You have 7 "), message
        assert entitlements.FEATURES[feature].label in message

    def test_the_instruction_does_not_mean_two_things(self, api, account):
        """"Remove one, or add more" in the same breath as a refusal
        to add: more of the thing, or more allowance?"""
        refused = _add(api, account, account["entities"][2])
        assert "or add more" not in refused.json()["detail"]["message"]


class TestItIsStillTheirListAlone:
    def test_another_client_cannot_add(self, api, account):
        assert _add(
            api, account, account["entities"][0], email="stranger@example.com"
        ).status_code == 403

    def test_another_client_cannot_read(self, api, account):
        assert api.get(
            f"/api/v1/clients/{account['client_id']}/watchlist",
            headers=_headers(api, "stranger@example.com"),
        ).status_code == 403


class TestThePageExists:
    def test_it_is_in_the_client_navigation(self):
        app = _rendered("App.tsx")
        assert '{ id: "watch"' in app
        assert re.search(r'"access",\s*"watch"', app), (
            "the page is not in the list a client's nav is built from"
        )

    def test_it_is_rendered_and_gated(self):
        app = _rendered("App.tsx")
        assert 'from "./watchlistEditor"' in app
        assert re.search(r"<WatchlistEditor[\s/>]", app)
        assert 'canSeeView("watch")' in app

    def test_it_reads_the_list_from_its_own_route(self):
        client = _rendered("api.ts")
        assert "clientWatchlist:" in client, (
            "the editor reads the watchlist out of the dashboard payload, "
            "so editing has to refetch the whole dashboard"
        )

    def test_adding_and_removing_both_have_callers(self):
        editor = _rendered("watchlistEditor.tsx")
        assert "api.createWatchlistItem(" in editor
        assert "api.deleteWatchlistItem(" in editor


class TestWhatTheClientIsTold:
    def test_the_cap_refusal_is_shown_rather_than_swallowed(self):
        editor = _rendered("watchlistEditor.tsx")
        assert "allowanceRefusal(error)" in editor, (
            "a client at their cap clicks and nothing happens"
        )

    def test_a_failed_read_does_not_read_as_an_empty_list(self):
        editor = _rendered("watchlistEditor.tsx")
        assert 't("watch.loadFailed")' in editor
        assert 't("watch.none")' in editor

    def test_a_name_that_is_not_in_the_registry_can_be_asked_for(self):
        """The registry is curated, so "not found" is not "does not
        exist" -- it is "nobody has added them yet"."""
        editor = _rendered("watchlistEditor.tsx")
        assert "api.requestEntity(" in editor
        assert 't("watch.notFound")' in editor

    def test_the_list_refresh_also_refreshes_the_dashboard(self):
        """The status line and every count are built from this list."""
        editor = _rendered("watchlistEditor.tsx")
        assert '"client-dashboard"' in editor

    @pytest.mark.parametrize("language", ["en", "mk", "sq"])
    def test_the_page_speaks_every_language(self, language):
        block = _i18n(language)
        for key in ("nav.watch", "watch.intro", "watch.none", "watch.remove",
                    "watch.add", "watch.loadFailed"):
            assert f'"{key}"' in block, f"{key} missing from {language}"
        if language != "en":
            assert "What you watch" not in block
