# -*- coding: utf-8 -*-
"""The canonical name is written once and read forever.

`canonical_name` is computed when a row is created and every lookup in
the product compares against the stored string: the curated lexicon
merge, the watchlist resolver, and the unique key
`(canonical_name, entity_type)` itself. So a change to `canonicalize()`
does not reach anything already stored. It quietly divides the table
into rows canonicalised the old way and rows canonicalised the new way,
and nothing reports it.

When the canonicaliser learned to fold Albanian ç and ë, **766 of the
corpus's 6,707 rows were left behind**. `Filipçe` kept the stored form
`filipçe` while the registry's own alias `Filipche` canonicalises to
`filipche`, so the lexicon merge compared two strings that should have
been one. Run as it stood, that merge moved 26 rows and left Венко
Филипче on 22 articles, with sixteen mentions of the health minister
sitting on rows the product treats as unknown names.

After recanonicalising first: 763 rows rewritten, 3 merged on the spot,
and the lexicon merge then found 31. Венко Филипче went 22 → 31
articles, Панче Тошковски 36 → 39 and approved, Бесар Дурмиши 17 → 23.
"""

import datetime as dt

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.api import main
from src.models.database import (
    Article,
    Client,
    ClientType,
    ClientWatchlistItem,
    Entity,
    EntityMention,
    EntityRole,
    EntityStatus,
    EntityType,
    RoleSourceKind,
    SavedBriefing,
    Source,
    SubscriptionPlan,
    User,
    UserRole,
    WatchlistItemType,
)
from src.processing.entity_registry import canonicalize

PASSWORD = "Str0ng-Passw0rd!"


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'canon.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app) as client:
        yield client
    settings.database_url = original


@pytest.fixture
def world(api):
    """A table carrying the shape the real one had."""
    session = main.SessionFactory()
    try:
        for model in (
            EntityRole, SavedBriefing, ClientWatchlistItem, EntityMention,
            Entity, Article, Source, Client,
        ):
            session.query(model).delete()
        session.commit()

        source = Source(
            name="Sitel", url="https://sitel.com.mk",
            country_code="mk", language="mk",
        )
        session.add(source)
        session.flush()
        articles = []
        for index in range(4):
            article = Article(
                source_id=source.id, title=f"Вест {index}",
                url=f"https://sitel.com.mk/{index}", content="текст",
                language="mk", content_hash=f"canon-{index}", word_count=20,
                published_at=dt.datetime(2026, 11, 20, 8, index),
            )
            session.add(article)
            articles.append(article)

        # Stale: stored before the fold, so it is not what the current
        # canonicaliser produces.
        stale = Entity(
            name="Filipçe", canonical_name="filipçe",
            entity_type=EntityType.PERSON, status=EntityStatus.NEEDS_REVIEW,
            total_mentions=2,
        )
        # Fresh: already correct, and must not be touched.
        fresh = Entity(
            name="Венко Филипче", canonical_name="венко филипче",
            entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
            total_mentions=9,
        )
        session.add_all([stale, fresh])
        session.flush()
        session.add(EntityMention(
            entity_id=stale.id, article_id=articles[0].id, mention_count=1,
        ))
        session.add(EntityMention(
            entity_id=fresh.id, article_id=articles[1].id, mention_count=1,
        ))
        session.commit()
        ids = {
            "stale_id": stale.id, "fresh_id": fresh.id,
            "article_ids": [article.id for article in articles],
        }
        if not session.query(User).filter(User.email == "ops@example.com").first():
            session.add(User(
                email="ops@example.com", name="Ops",
                password_hash=main._hash_password(PASSWORD),
                role=UserRole.ADMIN,
            ))
            session.commit()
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


class TestTheReport:
    def test_it_finds_the_stale_rows(self, api, world):
        response = api.post(
            "/api/v1/admin/entities/recanonicalize", headers=world["headers"],
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["dry_run"] is True
        assert body["stale"] == 1
        assert body["sample"][0]["stored"] == "filipçe"
        assert body["sample"][0]["would_be"] == "filipche"

    def test_a_report_writes_nothing(self, api, world):
        api.post("/api/v1/admin/entities/recanonicalize", headers=world["headers"])
        session = _session()
        try:
            assert session.get(Entity, world["stale_id"]).canonical_name == "filipçe"
        finally:
            session.close()

    def test_a_client_cannot_run_it(self, api, world):
        refused = api.post("/api/v1/admin/entities/recanonicalize?dry_run=false")
        assert refused.status_code in (401, 403)


class TestRewriting:
    def test_the_stale_row_is_rewritten(self, api, world):
        response = api.post(
            "/api/v1/admin/entities/recanonicalize?dry_run=false",
            headers=world["headers"],
        )
        assert response.status_code == 200, response.text
        assert response.json()["rewritten"] == 1
        session = _session()
        try:
            assert session.get(Entity, world["stale_id"]).canonical_name == "filipche"
        finally:
            session.close()

    def test_a_row_that_was_already_right_is_left_alone(self, api, world):
        session = _session()
        try:
            before = session.get(Entity, world["fresh_id"]).canonical_name
        finally:
            session.close()
        api.post(
            "/api/v1/admin/entities/recanonicalize?dry_run=false",
            headers=world["headers"],
        )
        session = _session()
        try:
            assert session.get(Entity, world["fresh_id"]).canonical_name == before
        finally:
            session.close()


class TestWhatCollides:
    """Two rows that differed only in an unfolded letter become one."""

    @pytest.fixture
    def twins(self, world):
        session = _session()
        try:
            folded = Entity(
                name="Koço Qendro", canonical_name="koço qendro",
                entity_type=EntityType.PERSON, status=EntityStatus.NEEDS_REVIEW,
                total_mentions=1,
            )
            unfolded = Entity(
                name="Koço Qëndro", canonical_name="koço qëndro",
                entity_type=EntityType.PERSON, status=EntityStatus.NEEDS_REVIEW,
                total_mentions=5,
            )
            session.add_all([folded, unfolded])
            session.flush()
            session.add(EntityMention(
                entity_id=folded.id, article_id=world["article_ids"][2],
                mention_count=1,
            ))
            session.add(EntityMention(
                entity_id=unfolded.id, article_id=world["article_ids"][3],
                mention_count=1,
            ))
            session.commit()
            return {**world, "folded_id": folded.id, "unfolded_id": unfolded.id}
        finally:
            session.close()

    def test_they_are_reported_as_one_merge(self, api, twins):
        body = api.post(
            "/api/v1/admin/entities/recanonicalize", headers=twins["headers"],
        ).json()
        assert body["merges"] == 1

    def test_the_busier_row_survives_and_takes_the_mentions(self, api, twins):
        response = api.post(
            "/api/v1/admin/entities/recanonicalize?dry_run=false",
            headers=twins["headers"],
        )
        assert response.status_code == 200, response.text
        session = _session()
        try:
            survivor = session.get(Entity, twins["unfolded_id"])
            merged = session.get(Entity, twins["folded_id"])
            assert survivor.status == EntityStatus.APPROVED
            assert merged.status == EntityStatus.HIDDEN
            articles = {
                row.article_id for row in
                session.query(EntityMention)
                .filter(EntityMention.entity_id == survivor.id).all()
            }
            assert articles == {
                twins["article_ids"][2], twins["article_ids"][3],
            }
        finally:
            session.close()

    def test_the_merged_row_keeps_its_old_canonical_name(self, api, twins):
        """Two rows cannot hold one key.

        Rewriting the hidden duplicate onto the survivor's new canonical
        name is refused by the database, and nothing reads the canonical
        name of a row the product no longer shows.
        """
        api.post(
            "/api/v1/admin/entities/recanonicalize?dry_run=false",
            headers=twins["headers"],
        )
        session = _session()
        try:
            survivor = session.get(Entity, twins["unfolded_id"])
            merged = session.get(Entity, twins["folded_id"])
            assert survivor.canonical_name == canonicalize("Koço Qëndro")
            assert merged.canonical_name != survivor.canonical_name
        finally:
            session.close()

    def test_a_row_already_holding_the_target_name_survives(self, api, world):
        """Otherwise the rewrite is refused by the unique key.

        The key is unique, so at most one row can already hold the
        canonical form the group is heading for. If that row were merged
        away it would keep holding it as a hidden duplicate, and
        rewriting the survivor onto the same value would fail.
        """
        session = _session()
        try:
            correct = Entity(
                name="Qendro", canonical_name="qendro",
                entity_type=EntityType.PERSON, status=EntityStatus.NEEDS_REVIEW,
                total_mentions=1,
            )
            busier = Entity(
                name="Qëndro", canonical_name="qëndro",
                entity_type=EntityType.PERSON, status=EntityStatus.NEEDS_REVIEW,
                total_mentions=99,
            )
            session.add_all([correct, busier])
            session.commit()
            correct_id, busier_id = correct.id, busier.id
        finally:
            session.close()

        response = api.post(
            "/api/v1/admin/entities/recanonicalize?dry_run=false",
            headers=world["headers"],
        )
        assert response.status_code == 200, response.text
        session = _session()
        try:
            assert session.get(Entity, correct_id).status == EntityStatus.APPROVED
            assert session.get(Entity, busier_id).status == EntityStatus.HIDDEN
        finally:
            session.close()


class TestNothingIsLeftPointingAtAHiddenRow:
    """Five tables carry an entities.id; the merge moved one of them.

    A watchlist item left pointing at the hidden duplicate goes on
    referring to a row the product no longer shows -- so a client
    watching a name through a resolved id would, after the merge that
    was meant to improve their coverage, match nothing at all.
    """

    @pytest.fixture
    def pointing_at_the_duplicate(self, world):
        session = _session()
        try:
            account = Client(
                name="Press desk", email="desk@example.com",
                client_type=ClientType.POLITICAL_FIGURE,
                plan=SubscriptionPlan.ENTERPRISE,
                country_code="mk", language="mk",
            )
            session.add(account)
            session.flush()
            session.add(ClientWatchlistItem(
                client_id=account.id, item_type=WatchlistItemType.ENTITY,
                label="Filipçe", value="Filipçe", entity_id=world["stale_id"],
            ))
            session.add(SavedBriefing(
                client_id=account.id, title="Досие", briefing_type="entity",
                entity_id=world["stale_id"], payload={},
            ))
            session.add(EntityRole(
                entity_id=world["stale_id"], role="министер за здравство",
                role_key="minister_health", source_kind=RoleSourceKind.WIKIDATA,
                source_url="https://www.wikidata.org/wiki/Q1",
                source_ref="Q1-P39-a",
            ))
            session.commit()
            return {**world, "client_id": account.id}
        finally:
            session.close()

    def _merge(self, api, ids):
        response = api.post(
            f"/api/v1/admin/entities/{ids['stale_id']}/merge",
            headers=ids["headers"],
            json={"target_entity_id": ids["fresh_id"]},
        )
        assert response.status_code == 200, response.text

    def test_the_watchlist_item_follows_the_merge(
        self, api, pointing_at_the_duplicate,
    ):
        ids = pointing_at_the_duplicate
        self._merge(api, ids)
        session = _session()
        try:
            item = (
                session.query(ClientWatchlistItem)
                .filter(ClientWatchlistItem.client_id == ids["client_id"]).first()
            )
            assert item.entity_id == ids["fresh_id"]
            assert session.get(Entity, item.entity_id).status == (
                EntityStatus.APPROVED
            )
        finally:
            session.close()

    def test_the_saved_briefing_follows_the_merge(
        self, api, pointing_at_the_duplicate,
    ):
        ids = pointing_at_the_duplicate
        self._merge(api, ids)
        session = _session()
        try:
            briefing = session.query(SavedBriefing).first()
            assert briefing.entity_id == ids["fresh_id"]
        finally:
            session.close()

    def test_the_office_record_follows_the_merge(
        self, api, pointing_at_the_duplicate,
    ):
        ids = pointing_at_the_duplicate
        self._merge(api, ids)
        session = _session()
        try:
            role = session.query(EntityRole).first()
            assert role.entity_id == ids["fresh_id"]
        finally:
            session.close()

    def test_every_office_record_moves_whole(
        self, api, pointing_at_the_duplicate,
    ):
        """`uq_entity_role_source_ref` is unique across the table, not
        per entity, so the same statement cannot be recorded against
        both spellings of a name and repointing cannot collide. Several
        sources saying the same thing are several records, and all of
        them move."""
        ids = pointing_at_the_duplicate
        session = _session()
        try:
            session.add(EntityRole(
                entity_id=ids["stale_id"], role="министер за здравство",
                role_key="minister_health", source_kind=RoleSourceKind.ASSEMBLY,
                source_url="https://sobranie.mk/1", source_ref="Q1-P39-a",
            ))
            session.commit()
        finally:
            session.close()

        self._merge(api, ids)

        session = _session()
        try:
            roles = session.query(EntityRole).all()
            assert len(roles) == 2
            assert all(role.entity_id == ids["fresh_id"] for role in roles)
            assert {role.source_kind for role in roles} == {
                RoleSourceKind.WIKIDATA, RoleSourceKind.ASSEMBLY,
            }
        finally:
            session.close()

    def test_the_client_still_matches_the_name_afterwards(
        self, api, pointing_at_the_duplicate,
    ):
        """The point of all of it."""
        from src.search.client_articles import matching_watchlist_articles

        ids = pointing_at_the_duplicate
        self._merge(api, ids)
        session = _session()
        try:
            account = session.get(Client, ids["client_id"])
            item = (
                session.query(ClientWatchlistItem)
                .filter(ClientWatchlistItem.client_id == account.id).first()
            )
            matched = matching_watchlist_articles(
                session, account, [item],
                dt.datetime(2026, 11, 1), limit=50,
            )
        finally:
            session.close()
        assert {row.id for row in matched} >= set(ids["article_ids"][:2])
