"""The review queue, which is this product's operator bottleneck.

Three features wait on it. The weekly brief will not name somebody
who is unreviewed, precedent search will not take them as a subject,
and the Wikidata office import files new names into it. So what the
queue costs per decision is what those features cost to turn on.

Measured on a real 1,578-article corpus: 562 names waiting, of which
529 appeared in exactly one outlet and 504 in exactly one article.
Against that, the old screen showed a name and a mention count --
"Ристо Шишков, 20 mentions" -- and offered one PATCH per decision.
Nobody was going to start, and nobody had.

Two changes, guarded here. The queue says what shape it is in and
serves the names several outlets carry before the ones seen once. And
each row carries the three facts that settle it: how many outlets,
how many articles, and one sentence the name appears in.
"""

import datetime

import pytest
from fastapi.testclient import TestClient

from src.api import main
from src.api.main import _tidy_snippet, review_tier
from src.clock import utc_now
from src.models.database import (
    Article,
    Entity,
    EntityMention,
    EntityStatus,
    EntityType,
    Source,
    User,
    UserRole,
)

PASSWORD = "Str0ng-Passw0rd!"


@pytest.fixture()
def db(tmp_path, monkeypatch):
    from src.models.database import create_all_tables, get_engine, get_session_factory

    engine = get_engine(f"sqlite:///{tmp_path / 'review.db'}")
    create_all_tables(engine)
    factory = get_session_factory(engine)
    monkeypatch.setattr(main, "SessionFactory", factory)
    session = factory()
    yield session
    session.close()


@pytest.fixture()
def staff(db):
    user = User(
        email="staff@example.com", name="Staff", role=UserRole.ANALYST,
        is_active=True, password_hash=main._hash_password(PASSWORD),
    )
    db.add(user)
    db.commit()
    return user


@pytest.fixture()
def client(db):
    return TestClient(main.app)


@pytest.fixture()
def headers(client, staff):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "staff@example.com", "password": PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _source(db, name):
    url = f"https://{name.lower()}.example"
    existing = db.query(Source).filter(Source.url == url).first()
    if existing:
        return existing
    source = Source(name=name, url=url, country_code="mk", language="mk",
                    reliability_score=0.8)
    db.add(source)
    db.flush()
    return source


def _queued(db, name, *, outlets, articles_per_outlet=1, snippet="Контекст."):
    entity = Entity(
        name=name, canonical_name=name.lower(), entity_type=EntityType.PERSON,
        status=EntityStatus.NEEDS_REVIEW, total_mentions=len(outlets) * articles_per_outlet,
    )
    db.add(entity)
    db.flush()
    index = 0
    for outlet in outlets:
        source = _source(db, outlet)
        for _ in range(articles_per_outlet):
            index += 1
            article = Article(
                source_id=source.id, title=f"{name} {index}", content="Текст.",
                url=f"{source.url}/{name}-{index}", content_hash=f"{name}-{index}",
                language="mk", published_at=utc_now(),
            )
            db.add(article)
            db.flush()
            db.add(EntityMention(entity_id=entity.id, article_id=article.id,
                                 context_snippet=snippet))
    db.flush()
    return entity


# --- the tiers ---------------------------------------------------------

@pytest.mark.parametrize("sources,articles,expected", [
    (3, 9, "corroborated"),
    (2, 2, "corroborated"),
    (1, 7, "repeated"),
    (1, 2, "repeated"),
    (1, 1, "thin"),
    (0, 0, "thin"),
])
def test_evidence_decides_the_tier(sources, articles, expected):
    assert review_tier(sources, articles) == expected


def test_the_queue_says_what_shape_it_is_in(db, client, headers):
    """A reviewer opening 562 undifferentiated rows does not start.
    One told that 33 are carried by more than one outlet does."""
    _queued(db, "Many Outlets", outlets=["A1on", "Sitel", "Kurir"])
    _queued(db, "One Outlet Often", outlets=["Vecer"], articles_per_outlet=4)
    _queued(db, "Seen Once", outlets=["Brif"])
    db.commit()

    body = client.get("/api/v1/admin/entities/review/summary", headers=headers).json()

    assert body["total_queued"] == 3
    assert body["corroborated"] == 1
    assert body["repeated"] == 1
    assert body["thin"] == 1
    assert "carried by more than one outlet" in body["note"]


def test_the_queue_serves_one_tier_at_a_time(db, client, headers):
    _queued(db, "Many Outlets", outlets=["A1on", "Sitel"])
    _queued(db, "Seen Once", outlets=["Brif"])
    db.commit()

    corroborated = client.get(
        "/api/v1/admin/entities/review?tier=corroborated", headers=headers,
    ).json()
    thin = client.get("/api/v1/admin/entities/review?tier=thin", headers=headers).json()

    assert [row["name"] for row in corroborated["candidates"]] == ["Many Outlets"]
    assert [row["name"] for row in thin["candidates"]] == ["Seen Once"]
    # And the counts are the same whichever page you are on.
    assert corroborated["total_queued"] == thin["total_queued"] == 2


def test_an_unknown_tier_is_refused_rather_than_served_as_everything(db, client, headers):
    response = client.get("/api/v1/admin/entities/review?tier=whatever", headers=headers)
    assert response.status_code == 400


# --- the evidence ------------------------------------------------------

def test_each_row_carries_what_a_decision_needs(db, client, headers):
    """A name and a mention count does not tell anybody whether this is
    a politician or a scraper artefact."""
    _queued(db, "Владимир Путин", outlets=["Infomax", "Lokalno"],
            articles_per_outlet=2,
            snippet="Американскиот претседател Доналд Трамп соопшти.")
    db.commit()

    row = client.get(
        "/api/v1/admin/entities/review?tier=corroborated", headers=headers,
    ).json()["candidates"][0]

    assert row["source_count"] == 2
    assert sorted(row["outlets"]) == ["Infomax", "Lokalno"]
    assert row["article_count"] == 4
    assert "Доналд Трамп" in row["example"]
    assert row["evidence_tier"] == "corroborated"


@pytest.mark.parametrize("snippet,expected", [
    # A number alone on a line is a comment count the scraper left at
    # the edge of the window.
    ("27\nАмериканскиот претседател соопшти.", "Американскиот претседател соопшти."),
    ("  |  \nВучиќевиќ со крената тупаница", "Вучиќевиќ со крената тупаница"),
    # A number inside a line is part of the sentence. Stripping leading
    # digits wholesale turned this into "година беше тешка".
    ("2026 година беше тешка", "2026 година беше тешка"),
    ("Нормална реченица.", "Нормална реченица."),
    ("", ""),
])
def test_the_one_line_a_reviewer_reads_is_tidied_not_mangled(snippet, expected):
    assert _tidy_snippet(snippet) == expected


# --- deciding many at once ---------------------------------------------

def test_many_names_are_decided_in_one_call(db, client, headers):
    """Approving thirty names was thirty requests, which is a large
    part of why the queue stood at 562."""
    ids = [
        _queued(db, f"Name {index}", outlets=["A1on", "Sitel"]).id
        for index in range(5)
    ]
    db.commit()

    response = client.post(
        "/api/v1/admin/entities/review/bulk",
        json={"entity_ids": ids, "status": "approved"}, headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["updated"] == 5
    for entity in db.query(Entity).all():
        db.refresh(entity)
        assert entity.status == EntityStatus.APPROVED
        # Each row keeps its own audit trail; only the round trip is shared.
        assert entity.reviewed_at is not None
        assert entity.metadata_json["reviewed_by"] == "staff@example.com"


def test_bulk_will_not_rename_or_retype(db, client, headers):
    """Those are per-entity judgements and a bulk control that offered
    them would be a way to mislabel fifty names at once."""
    entity = _queued(db, "Name", outlets=["A1on", "Sitel"])
    db.commit()

    response = client.post(
        "/api/v1/admin/entities/review/bulk",
        json={"entity_ids": [entity.id], "status": "needs_review"}, headers=headers,
    )

    assert response.status_code == 400
    assert "approve or hide" in response.json()["detail"]


def test_an_id_that_is_already_gone_is_skipped_not_fatal(db, client, headers):
    entity = _queued(db, "Name", outlets=["A1on", "Sitel"])
    db.commit()

    response = client.post(
        "/api/v1/admin/entities/review/bulk",
        json={"entity_ids": [entity.id, 999999], "status": "hidden"}, headers=headers,
    )

    body = response.json()
    assert body["updated"] == 1
    assert body["skipped"] == [999999]


def test_bulk_review_requires_staff(client):
    response = client.post(
        "/api/v1/admin/entities/review/bulk",
        json={"entity_ids": [1], "status": "approved"},
    )
    assert response.status_code == 401
