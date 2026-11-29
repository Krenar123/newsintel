# -*- coding: utf-8 -*-
"""A name somebody typed, and the entity the product knows.

The create route took `entity_id` from whoever called it and resolved
nothing itself, so in practice every watchlist item was a string. On the
processed corpus (1,578 articles, 13,998 mentions) the difference that
makes, for "Христијан Мицкоски" typed into the box:

    matched by text          95 articles
    matched by registry id  116 articles

and for "Венко Филипче":

    matched by text          29 articles
    matched by registry id   22 articles

Opposite directions, and both real. The id catches the inflected and
capitalised forms; the text catches "Filipçe", which the registry has
not learned. So an id is attached *and* the text keeps matching, and
nobody watching a name sees less than they saw yesterday.
"""

import datetime as dt

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.api import main
from src.clock import utc_now
from src.models.database import (
    Client,
    ClientType,
    ClientWatchlistItem,
    Entity,
    EntityStatus,
    EntityType,
    SubscriptionPlan,
    User,
    UserRole,
    WatchlistItemType,
)
from src.search import watchlist_resolution

PASSWORD = "Str0ng-Passw0rd!"


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'resolution.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app) as client:
        yield client
    settings.database_url = original


@pytest.fixture
def world(api):
    """A registry with one approved figure, and an operator."""
    session = main.SessionFactory()
    try:
        session.query(ClientWatchlistItem).delete()
        session.query(Entity).delete()
        session.query(Client).delete()
        session.commit()

        figure = Entity(
            name="Христијан Мицкоски", canonical_name="христијан мицкоски",
            entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
            total_mentions=116,
        )
        pending = Entity(
            name="Непотврдено име", canonical_name="непотврдено име",
            entity_type=EntityType.PERSON, status=EntityStatus.NEEDS_REVIEW,
            total_mentions=4,
        )
        session.add_all([figure, pending])
        account = Client(
            name="Press desk", email="desk@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.ENTERPRISE, country_code="mk", language="mk",
        )
        session.add(account)
        session.flush()
        if not session.query(User).filter(User.email == "ops@example.com").first():
            session.add(User(
                email="ops@example.com", name="Ops",
                password_hash=main._hash_password(PASSWORD),
                role=UserRole.ADMIN,
            ))
        session.commit()
        ids = {
            "client_id": account.id,
            "figure_id": figure.id,
            "pending_id": pending.id,
        }
    finally:
        session.close()
    login = api.post("/api/v1/auth/login", json={
        "email": "ops@example.com", "password": PASSWORD,
    })
    assert login.status_code == 200, login.text
    ids["headers"] = {"Authorization": f"Bearer {login.json()['access_token']}"}
    return ids


def _session():
    return main.SessionFactory()


class TestWhatANameMeans:
    def test_a_full_name_finds_its_entity(self, world):
        session = _session()
        try:
            outcome = watchlist_resolution.resolve(
                session, "Христијан Мицкоски", country_code="mk",
            )
        finally:
            session.close()
        assert outcome.entity_id == world["figure_id"]
        assert outcome.reason == "matched_name"

    def test_a_surname_finds_him_through_the_curated_registry(self, world):
        """The `entities` table does not hold "Мицкоски"; the registry
        knows it is one of his aliases."""
        session = _session()
        try:
            outcome = watchlist_resolution.resolve(
                session, "Мицкоски", country_code="mk",
            )
        finally:
            session.close()
        assert outcome.entity_id == world["figure_id"]
        assert outcome.reason == "matched_alias"

    def test_a_latin_spelling_finds_him_too(self, world):
        session = _session()
        try:
            outcome = watchlist_resolution.resolve(
                session, "Mickoski", country_code="mk",
            )
        finally:
            session.close()
        assert outcome.entity_id == world["figure_id"]

    def test_a_name_nobody_has_heard_of_resolves_to_nothing(self, world):
        session = _session()
        try:
            outcome = watchlist_resolution.resolve(
                session, "Никој Никојовски", country_code="mk",
            )
        finally:
            session.close()
        assert outcome.entity_id is None
        assert outcome.reason == "not_found"

    def test_an_empty_name_resolves_to_nothing(self, world):
        session = _session()
        try:
            for typed in ("", "   "):
                outcome = watchlist_resolution.resolve(
                    session, typed, country_code="mk",
                )
                assert outcome.entity_id is None
                assert outcome.reason == "not_found"
        finally:
            session.close()

    def test_an_unreviewed_entity_is_never_attached(self, world):
        """The review gate decides what may be shown to a client as a
        fact about them, and an id on a watchlist item is exactly that."""
        session = _session()
        try:
            outcome = watchlist_resolution.resolve(
                session, "Непотврдено име", country_code="mk",
            )
        finally:
            session.close()
        assert outcome.entity_id is None

    def test_two_entities_of_the_same_name_are_not_guessed_between(self, world):
        """A wrong id silently answers every question about somebody else."""
        session = _session()
        try:
            session.add(Entity(
                name="Христијан Мицкоски", canonical_name="христијан мицкоски",
                entity_type=EntityType.ORGANIZATION,
                status=EntityStatus.APPROVED, total_mentions=900,
            ))
            session.commit()
            outcome = watchlist_resolution.resolve(
                session, "Христијан Мицкоски", country_code="mk",
            )
        finally:
            session.close()
        assert outcome.entity_id is None
        assert outcome.reason == "ambiguous"
        assert len(outcome.candidates) == 2


class TestThroughTheCreateRoute:
    def _create(self, api, world, **body):
        payload = {
            "item_type": "entity", "label": "Христијан Мицкоски",
            "value": "Христијан Мицкоски",
        }
        payload.update(body)
        return api.post(
            f"/api/v1/clients/{world['client_id']}/watchlist",
            headers=world["headers"], json=payload,
        )

    def test_the_name_arrives_already_resolved(self, api, world):
        response = self._create(api, world)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["entity_id"] == world["figure_id"]
        assert body["resolution"]["reason"] == "matched_name"
        assert body["resolution"]["entity_name"] == "Христијан Мицкоски"

    def test_an_unknown_name_is_still_accepted(self, api, world):
        """Unresolved is not refused: the text still matches, which is
        how every watchlist item matched before any of this."""
        response = self._create(
            api, world, label="Никој", value="Никој Никојовски",
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["entity_id"] is None
        assert body["resolution"]["reason"] == "not_found"

    def test_an_operator_s_own_choice_is_not_overwritten(self, api, world):
        """Somebody who picked a row from the entity search knows better
        than a string match does."""
        response = self._create(
            api, world, label="Ставено рачно", value="Христијан Мицкоски",
            entity_id=world["pending_id"],
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["entity_id"] == world["pending_id"]
        assert body["resolution"]["reason"] == "chosen_from_registry"

    def test_a_topic_is_not_resolved_to_a_person(self, api, world):
        response = self._create(
            api, world, item_type="topic", label="Енергија", value="енергија",
        )
        assert response.status_code == 200, response.text
        assert response.json()["entity_id"] is None
        assert response.json()["resolution"]["reason"] == "not_applicable"


class TestCatchingUpOnWhatExists:
    @pytest.fixture
    def unresolved_items(self, world):
        session = _session()
        try:
            for label, value in [
                ("Мицкоски", "Мицкоски"),
                ("Никој", "Никој Никојовски"),
            ]:
                session.add(ClientWatchlistItem(
                    client_id=world["client_id"],
                    item_type=WatchlistItemType.ENTITY,
                    label=label, value=value,
                ))
            session.commit()
        finally:
            session.close()
        return world

    def test_the_pass_reports_before_it_changes_anything(
        self, api, unresolved_items,
    ):
        world = unresolved_items
        response = api.post(
            "/api/v1/admin/watchlist/resolve", headers=world["headers"],
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["applied"] is False
        assert body["considered"] == 2
        assert [row["typed"] for row in body["resolved"]] == ["Мицкоски"]
        assert [row["typed"] for row in body["unresolved"]] == ["Никој Никојовски"]

        session = _session()
        try:
            still = (
                session.query(ClientWatchlistItem)
                .filter(ClientWatchlistItem.value == "Мицкоски")
                .first()
            )
            assert still.entity_id is None, "a report wrote to the database"
        finally:
            session.close()

    def test_applying_attaches_the_ids(self, api, unresolved_items):
        world = unresolved_items
        response = api.post(
            "/api/v1/admin/watchlist/resolve?apply=true", headers=world["headers"],
        )
        assert response.status_code == 200, response.text
        assert response.json()["applied"] is True

        session = _session()
        try:
            resolved = (
                session.query(ClientWatchlistItem)
                .filter(ClientWatchlistItem.value == "Мицкоски")
                .first()
            )
            unknown = (
                session.query(ClientWatchlistItem)
                .filter(ClientWatchlistItem.value == "Никој Никојовски")
                .first()
            )
            assert resolved.entity_id == world["figure_id"]
            assert unknown.entity_id is None
        finally:
            session.close()

    def test_an_item_that_already_has_an_id_is_left_alone(
        self, api, unresolved_items,
    ):
        """Including one an operator chose by hand.

        A catch-up pass that re-decides settled items would quietly
        overrule every manual choice anybody has ever made, and the run
        reads as "2 resolved" either way.
        """
        world = unresolved_items
        session = _session()
        try:
            chosen = ClientWatchlistItem(
                client_id=world["client_id"], item_type=WatchlistItemType.ENTITY,
                label="Рачно", value="Христијан Мицкоски",
                entity_id=world["pending_id"],
            )
            session.add(chosen)
            session.commit()
            chosen_id = chosen.id
        finally:
            session.close()

        response = api.post(
            "/api/v1/admin/watchlist/resolve?apply=true", headers=world["headers"],
        )
        assert response.status_code == 200, response.text
        touched = {row["watchlist_item_id"] for row in response.json()["resolved"]}
        assert chosen_id not in touched

        session = _session()
        try:
            assert session.get(ClientWatchlistItem, chosen_id).entity_id == (
                world["pending_id"]
            )
        finally:
            session.close()

    def test_a_client_cannot_run_it(self, api, unresolved_items):
        refused = api.post("/api/v1/admin/watchlist/resolve?apply=true")
        assert refused.status_code in (401, 403)


class TestResolvingNeverLosesAnArticle:
    """The promise the whole design rests on."""

    def test_attaching_an_id_only_adds(self, api, world):
        from src.models.database import (
            Article, EntityMention, Source, get_session_factory,
        )
        from src.search.client_articles import matching_watchlist_articles
        from src.search.normalization import search_blob

        session = _session()
        try:
            source = Source(
                name="Sitel", url="https://sitel.com.mk",
                country_code="mk", language="mk",
            )
            session.add(source)
            session.flush()
            # Three the text catches, one only the registry knows about.
            titles = [
                "Мицкоски обвини дека опозицијата лаже",
                "Реакција: Мицкоски нема докази",
                "Спорна изјава за Мицкоски",
            ]
            for index, title in enumerate(titles):
                session.add(Article(
                    source_id=source.id, title=title,
                    url=f"https://sitel.com.mk/t{index}", content=title,
                    search_text=search_blob(title, title), language="mk",
                    content_hash=f"loss-{index}", word_count=20,
                    published_at=utc_now() - dt.timedelta(hours=index + 1),
                    is_processed=True,
                ))
            only_entity = Article(
                source_id=source.id, title="Премиерот за буџетот",
                url="https://sitel.com.mk/only-entity",
                content="Премиерот за буџетот",
                search_text=search_blob("Премиерот за буџетот", "Премиерот за буџетот"),
                language="mk", content_hash="loss-entity", word_count=20,
                published_at=utc_now() - dt.timedelta(hours=4), is_processed=True,
            )
            session.add(only_entity)
            session.flush()
            session.add(EntityMention(
                entity_id=world["figure_id"], article_id=only_entity.id,
                mention_count=1,
            ))
            account = session.get(Client, world["client_id"])
            item = ClientWatchlistItem(
                client_id=account.id, item_type=WatchlistItemType.ENTITY,
                label="Мицкоски", value="Мицкоски",
            )
            session.add(item)
            session.commit()

            since = utc_now() - dt.timedelta(days=1)
            before = {
                row.id for row in
                matching_watchlist_articles(session, account, [item], since, limit=50)
            }
            item.entity_id = world["figure_id"]
            session.commit()
            after = {
                row.id for row in
                matching_watchlist_articles(session, account, [item], since, limit=50)
            }
        finally:
            session.close()

        assert before <= after, "resolving the name lost coverage"
        assert only_entity.id in after
        assert len(after) == len(before) + 1


class TestTheChecklistSaysWhichNamesAreStrings:
    def test_it_counts_the_unresolved(self, api, world):
        session = _session()
        try:
            session.add(ClientWatchlistItem(
                client_id=world["client_id"], item_type=WatchlistItemType.ENTITY,
                label="Никој", value="Никој Никојовски",
            ))
            session.commit()
        finally:
            session.close()
        response = api.get(
            "/api/v1/admin/launch-checklist", headers=world["headers"],
        )
        assert response.status_code == 200, response.text
        checks = {check["key"]: check for check in response.json()["checks"]}
        assert "watchlist_names_resolved" in checks
        check = checks["watchlist_names_resolved"]
        assert check["status"] == "warn"
        assert "plain text" in check["detail"]
