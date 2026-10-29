"""A general reader gets plain language, and never invented significance."""

import datetime

import pytest

from src.clock import utc_now
from src.intelligence.digest import (
    GENERAL_READER_TYPES,
    build_reader_digest,
    is_general_reader,
    story_reach,
)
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
    WatchlistItemType,
    create_all_tables,
    get_engine,
    get_session_factory,
)

NOW = utc_now()

# Words that belong to the operator's product, not the reader's.
JARGON = [
    "watchlist", "risk signal", "evidence", "client", "severity",
    "high-priority", "escalat", "source-backed", "factual conclusion",
]


@pytest.fixture
def db(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path / 'digest.db'}")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def source(db):
    record = Source(name="Telma", url="https://telma.example", country_code="mk", language="mk")
    db.add(record)
    db.commit()
    return record


@pytest.fixture
def reader():
    return Client(
        name="Diaspora Reader",
        email="reader@example.com",
        client_type=ClientType.DIASPORA,
        plan=SubscriptionPlan.BASIC,
        country_code="mk",
    )


@pytest.fixture
def watchlist():
    return [ClientWatchlistItem(
        client_id=1,
        item_type=WatchlistItemType.ENTITY,
        label="Izet Mexhiti",
        value="Izet Mexhiti",
    )]


def make_article(db, source, title, *, days_ago=0, people=()):
    when = NOW - datetime.timedelta(days=days_ago)
    article = Article(
        source_id=source.id,
        url=f"https://news.example/{abs(hash(title)) % 1000000}",
        title=title,
        content=title,
        search_text=title,
        published_at=when,
        fetched_at=when,
        ingested_at=when,
        content_hash=f"h{abs(hash(title)) % 1000000}",
    )
    db.add(article)
    db.flush()
    for name in people:
        entity = db.query(Entity).filter(Entity.canonical_name == name.lower()).first()
        if entity is None:
            entity = Entity(
                name=name,
                canonical_name=name.lower(),
                entity_type=EntityType.PERSON,
                status=EntityStatus.APPROVED,
            )
            db.add(entity)
            db.flush()
        db.add(EntityMention(article_id=article.id, entity_id=entity.id, mention_count=1))
    db.commit()
    return article


def cluster_article(db, article, source, *, source_count, status):
    cluster = StoryCluster(
        country_code="mk",
        title=article.title,
        canonical_key=article.title.lower(),
        status=status,
        article_count=source_count,
        source_count=source_count,
    )
    db.add(cluster)
    db.flush()
    db.add(StoryClusterArticle(
        cluster_id=cluster.id, article_id=article.id, source_id=source.id
    ))
    db.commit()


def test_only_the_reading_tiers_get_the_plain_digest(reader):
    assert is_general_reader(reader)

    for client_type in (ClientType.POLITICAL_FIGURE, ClientType.JOURNALIST, ClientType.PR_AGENCY):
        assert not is_general_reader(Client(
            name="x", email="x@example.com", client_type=client_type,
            plan=SubscriptionPlan.PRO, country_code="mk",
        ))


def test_journalists_keep_the_source_trail_rather_than_a_simplification():
    """They are the one tier that wants the analyst view, so they must not
    be swept in with "everyone who is not a politician"."""
    assert ClientType.JOURNALIST not in GENERAL_READER_TYPES
    assert ClientType.MEDIA_ANALYST not in GENERAL_READER_TYPES


def test_an_empty_day_says_so_without_apologising(reader, watchlist):
    digest = build_reader_digest(reader, [], watchlist, {}, days=1)

    assert digest["headline"] == "Nothing new today about what you follow."
    assert digest["stories"] == []
    assert "does not always mean nothing happened" in digest["summary"]


def test_a_story_answers_the_four_questions(db, source, reader, watchlist):
    article = make_article(db, source, "Izet Mexhiti questioned over a tender",
                           people=["Izet Mexhiti"])
    cluster_article(db, article, source, source_count=4, status="validated")

    digest = build_reader_digest(
        reader, [article], watchlist, story_reach(db, [article]), days=1
    )
    story = digest["stories"][0]

    assert story["what_happened"] == "Izet Mexhiti questioned over a tender"
    assert story["who_is_involved"] == ["Izet Mexhiti"]
    assert story["why_you_see_this"] == "You follow Izet Mexhiti."
    assert story["how_widely_reported"] == "4 outlets have reported this."
    assert story["url"] == article.url


def test_a_single_outlet_story_is_labelled_unconfirmed(db, source, reader, watchlist):
    """The reason this tier exists: someone abroad cannot otherwise tell a
    confirmed report from one portal's claim."""
    article = make_article(db, source, "Claim about Izet Mexhiti", people=["Izet Mexhiti"])
    cluster_article(db, article, source, source_count=1, status="single_source")

    digest = build_reader_digest(
        reader, [article], watchlist, story_reach(db, [article]), days=1
    )

    assert digest["stories"][0]["confidence"] == "reported_once"
    assert "unconfirmed" in digest["stories"][0]["how_widely_reported"]


def test_two_outlets_reads_naturally(db, source, reader, watchlist):
    article = make_article(db, source, "Izet Mexhiti on the budget", people=["Izet Mexhiti"])
    cluster_article(db, article, source, source_count=2, status="multi_source")

    digest = build_reader_digest(
        reader, [article], watchlist, story_reach(db, [article]), days=1
    )

    assert digest["stories"][0]["how_widely_reported"] == "Two outlets have reported this."


def test_an_unclustered_story_is_unknown_not_single_source(db, source, reader, watchlist):
    """Absence of a cluster means we have not checked, which is not the same
    as having checked and found one outlet."""
    article = make_article(db, source, "Izet Mexhiti opens a school", people=["Izet Mexhiti"])

    digest = build_reader_digest(reader, [article], watchlist, {}, days=1)
    story = digest["stories"][0]

    assert story["confidence"] == "unknown"
    assert "not yet checked" in story["how_widely_reported"]
    assert "unconfirmed" not in story["how_widely_reported"]


def test_the_headline_leads_with_a_person_not_a_count(db, source, reader, watchlist):
    article = make_article(db, source, "A tender is reviewed", people=["Izet Mexhiti"])

    digest = build_reader_digest(reader, [article], watchlist, {}, days=1)

    assert digest["headline"] == "Izet Mexhiti is in the news today."


def test_the_headline_falls_back_to_a_count_without_names(db, source, reader, watchlist):
    article = make_article(db, source, "A tender is reviewed")

    digest = build_reader_digest(reader, [article], watchlist, {}, days=3)

    assert digest["headline"] == "1 story in the last 3 days about what you follow."


def test_the_summary_counts_outlets_and_flags_the_thin_ones(db, source, reader, watchlist):
    wide = make_article(db, source, "Izet Mexhiti tender review", people=["Izet Mexhiti"])
    thin = make_article(db, source, "Izet Mexhiti rumour", days_ago=1, people=["Izet Mexhiti"])
    cluster_article(db, wide, source, source_count=5, status="validated")
    cluster_article(db, thin, source, source_count=1, status="single_source")

    digest = build_reader_digest(
        reader, [wide, thin], watchlist, story_reach(db, [wide, thin]), days=2
    )

    assert "2 stories in the last 2 days" in digest["summary"]
    assert "1 of them were carried by several outlets" in digest["summary"]
    assert "1 has been reported by only one outlet so far" in digest["summary"]


def test_the_digest_never_speaks_the_operators_language(db, source, reader, watchlist):
    """The bug this fixes was wording, so the wording is what is pinned."""
    article = make_article(db, source, "Izet Mexhiti questioned", people=["Izet Mexhiti"])
    cluster_article(db, article, source, source_count=3, status="validated")

    digest = build_reader_digest(
        reader, [article], watchlist, story_reach(db, [article]), days=1
    )
    prose = " ".join([
        digest["headline"], digest["summary"], digest["note"],
        *(f"{s['why_you_see_this']} {s['how_widely_reported']}" for s in digest["stories"]),
    ]).casefold()

    found = [word for word in JARGON if word in prose]
    assert found == [], f"operator wording reached the reader: {found}"


def test_the_digest_says_what_it_does_not_cover(db, source, reader, watchlist):
    digest = build_reader_digest(reader, [], watchlist, {}, days=1)

    assert "not everything published" in digest["note"]


def test_unapproved_entities_are_not_named(db, source, reader, watchlist):
    """Entity review exists so half-extracted names never reach a client."""
    article = make_article(db, source, "A story", people=["Izet Mexhiti"])
    entity = db.query(Entity).filter(Entity.name == "Izet Mexhiti").one()
    entity.status = EntityStatus.NEEDS_REVIEW
    db.commit()

    digest = build_reader_digest(reader, [article], watchlist, {}, days=1)

    assert digest["stories"][0]["who_is_involved"] == []


def test_the_digest_is_capped(db, source, reader, watchlist):
    articles = [
        make_article(db, source, f"Story {index} about Izet Mexhiti", days_ago=index)
        for index in range(9)
    ]

    digest = build_reader_digest(reader, articles, watchlist, {}, days=9)

    assert len(digest["stories"]) == 6


def test_story_reach_is_one_query_for_the_whole_digest(db, source, reader, watchlist):
    articles = [make_article(db, source, f"Story {index}") for index in range(3)]
    for article in articles:
        cluster_article(db, article, source, source_count=2, status="multi_source")

    reach = story_reach(db, articles)

    assert set(reach) == {article.id for article in articles}
    assert story_reach(db, []) == {}


class TestThroughTheEndpoint:
    """The wiring: the right tier gets the digest, the others do not."""

    @pytest.fixture(scope="class")
    def api(self, tmp_path_factory):
        from fastapi.testclient import TestClient
        from config import settings
        from src.api import main

        url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'brief.db'}"
        original = settings.database_url
        settings.database_url = url
        with TestClient(main.app) as client:
            yield client
        settings.database_url = original

    @pytest.fixture(scope="class")
    def accounts(self, api):
        from src.api import main
        from src.models.database import User, UserRole

        session = main.SessionFactory()
        made = {}
        try:
            for key, client_type in (
                ("reader", ClientType.DIASPORA),
                ("figure", ClientType.POLITICAL_FIGURE),
            ):
                record = Client(
                    name=f"{key} account",
                    email=f"{key}@example.com",
                    client_type=client_type,
                    plan=SubscriptionPlan.PRO,
                    country_code="mk",
                )
                session.add(record)
                session.flush()
                session.add(User(
                    email=f"{key}.user@example.com",
                    name=key,
                    password_hash=main._hash_password("Str0ng-Passw0rd!"),
                    role=UserRole.CLIENT,
                    client_id=record.id,
                ))
                made[key] = record.id
            session.commit()
        finally:
            session.close()
        return made

    def _brief(self, api, key, client_id):
        login = api.post("/api/v1/auth/login", json={
            "email": f"{key}.user@example.com", "password": "Str0ng-Passw0rd!",
        })
        assert login.status_code == 200, login.text
        token = login.json()["access_token"]
        response = api.get(
            f"/api/v1/clients/{client_id}/briefs/daily?days=1",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200, response.text
        return response.json()

    def test_a_general_reader_gets_the_digest(self, api, accounts):
        brief = self._brief(api, "reader", accounts["reader"])

        assert brief["digest"] is not None
        assert brief["digest"]["headline"]
        assert "note" in brief["digest"]

    def test_a_political_figure_still_gets_the_working_view(self, api, accounts):
        """The operator summary is not replaced, only bypassed for one tier."""
        brief = self._brief(api, "figure", accounts["figure"])

        assert brief["digest"] is None
        assert brief["summary"]
        assert brief["recommended_actions"]
