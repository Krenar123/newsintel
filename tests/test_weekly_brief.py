"""The free weekly brief: what it may say, and what it must not cost.

This is the one unauthenticated data route in the product, and it is a
document the owner intends strangers to forward. Two consequences run
through every test here.

It must not be a way to spend money. Composition calls a model; the
public route reads a stored row and never composes, so nobody on the
internet can run up a bill by refreshing.

It must not name anybody a human has not approved. A wrong name in a
client's private review queue is a task. The same name in a public
newsletter is a correction, and the measured precision of the local
extractors is 52% (evals/entity_extraction/README.md).
"""

import datetime

import pytest
from fastapi.testclient import TestClient

from src.api import main
from src.clock import utc_now
from src.intelligence import weekly_brief as weekly
from src.models.database import (
    Article,
    Entity,
    EntityMention,
    EntityStatus,
    EntityType,
    SavedBriefing,
    Source,
    StoryCluster,
    StoryClusterArticle,
    User,
    UserRole,
)

PASSWORD = "Str0ng-Passw0rd!"


@pytest.fixture()
def db(tmp_path, monkeypatch):
    from src.models.database import create_all_tables, get_engine, get_session_factory

    engine = get_engine(f"sqlite:///{tmp_path / 'weekly.db'}")
    create_all_tables(engine)
    factory = get_session_factory(engine)
    monkeypatch.setattr(main, "SessionFactory", factory)
    session = factory()
    yield session
    session.close()


def _source(db, name, reliability=0.8):
    """One row per outlet, however many stories it carries."""
    url = f"https://{name.lower().replace(' ', '')}.example"
    existing = db.query(Source).filter(Source.url == url).first()
    if existing:
        return existing
    source = Source(
        name=name, url=url,
        country_code="mk", language="mk", reliability_score=reliability,
    )
    db.add(source)
    db.flush()
    return source


def _story(db, *, title, outlets, published, status="multi_source", content="Текст."):
    cluster = StoryCluster(
        country_code="mk", title=title, canonical_key=title[:80],
        status=status, article_count=len(outlets), source_count=len(outlets),
        average_reliability=0.8, first_published_at=published,
        last_published_at=published,
    )
    db.add(cluster)
    db.flush()
    articles = []
    for index, outlet in enumerate(outlets):
        source = _source(db, outlet)
        article = Article(
            source_id=source.id, title=f"{title} ({outlet})", content=content,
            url=f"https://{outlet.lower().replace(' ', '')}.example/{cluster.id}-{index}",
            content_hash=f"h-{cluster.id}-{index}", language="mk", published_at=published,
        )
        db.add(article)
        db.flush()
        db.add(StoryClusterArticle(cluster_id=cluster.id, article_id=article.id, source_id=source.id))
        articles.append(article)
    db.flush()
    return cluster, articles


def _monday(db, weeks_ago=0):
    window = weekly.week_window(utc_now())
    return window.start + datetime.timedelta(hours=10) - datetime.timedelta(weeks=weeks_ago)


# --- the window ---------------------------------------------------------

def test_the_week_runs_monday_to_sunday():
    sunday_evening = datetime.datetime(2026, 11, 29, 19, 0)
    window = weekly.week_window(sunday_evening)

    assert window.start == datetime.datetime(2026, 11, 23, 0, 0)
    assert window.end == datetime.datetime(2026, 11, 30, 0, 0)
    # Written on Sunday evening, it covers the week that is ending.
    assert window.start <= sunday_evening < window.end


def test_the_label_reads_as_a_date_range():
    window = weekly.week_window(datetime.datetime(2026, 11, 29, 19, 0))
    assert window.label == "23–29 November 2026"


# --- what it says about a story ----------------------------------------

def test_one_outlet_is_never_described_as_established():
    """The product's whole claim is that it says how far a story got."""
    story = weekly.BriefStory(
        cluster_id=1, title="A claim", source_count=1, article_count=1,
        status="single_source", outlets=["Infomax"], lead_url=None,
        lead_source="Infomax", lead_published_at=None, article_ids=[1], extract="",
    )
    assert "Only one outlet" in story.spread_sentence
    assert "unconfirmed" in story.spread_sentence


def test_several_outlets_are_counted_not_adjectived():
    story = weekly.BriefStory(
        cluster_id=1, title="A claim", source_count=4, article_count=4,
        status="multi_source", outlets=["A", "B", "C", "D"], lead_url=None,
        lead_source="A", lead_published_at=None, article_ids=[1], extract="",
    )
    assert story.spread_sentence == "4 outlets reported this."


def test_the_outlet_a_scraper_appended_is_dropped_from_the_headline():
    """Portals end the page title with their own name, in Cyrillic, while
    the source is registered under a Latin one -- so the two have to be
    compared through the transliteration the search layer already has."""
    assert weekly._clean_title(
        "Осум лица пренесени во болница - Нова Македонија", ["Nova Makedonija"],
    ) == "Осум лица пренесени во болница"
    # And a headline that merely contains a dash is left alone.
    assert weekly._clean_title(
        "Договорот за автопатот Скопје – Блаце е 191 милион евра", ["Nova Makedonija"],
    ) == "Договорот за автопатот Скопје – Блаце е 191 милион евра"


# --- selection ----------------------------------------------------------

def test_spread_beats_volume(db):
    """Ten pieces from one portal is a campaign; four from four portals
    is a week's news."""
    published = _monday(db)
    _story(db, title="One portal, many pieces", outlets=["Infomax"], published=published,
           status="single_source")
    cluster = db.query(StoryCluster).first()
    cluster.article_count = 10
    _story(db, title="Four portals", outlets=["A1on", "Sitel", "Kurir", "Vecer"],
           published=published)
    db.flush()

    stories = weekly.select_stories(db, country_code="mk", window=weekly.week_window())

    assert stories[0].title == "Four portals"


def test_last_week_is_not_this_week(db):
    _story(db, title="This week", outlets=["A1on", "Sitel"], published=_monday(db))
    _story(db, title="Last week", outlets=["A1on", "Sitel"], published=_monday(db, weeks_ago=1))
    db.flush()

    titles = [
        story.title
        for story in weekly.select_stories(db, country_code="mk", window=weekly.week_window())
    ]
    assert titles == ["This week"]


# --- the review gate ----------------------------------------------------

def _named_entity(db, article, name, status):
    entity = (
        db.query(Entity).filter(Entity.canonical_name == name.lower()).first()
    )
    if entity is None:
        entity = Entity(
            name=name, canonical_name=name.lower(),
            entity_type=EntityType.PERSON, status=status,
        )
        db.add(entity)
        db.flush()
    db.add(EntityMention(entity_id=entity.id, article_id=article.id, context_snippet=name))
    db.flush()
    return entity


def test_a_name_awaiting_review_is_never_printed(db):
    """The Interior Minister was the most reported name in a test week
    and `needs_review`, so the brief did not name him. That is the gate
    working, and it is the right trade for a public document."""
    published = _monday(db)
    _, first = _story(db, title="Story one", outlets=["A1on", "Sitel"], published=published)
    _, second = _story(db, title="Story two", outlets=["Kurir", "Vecer"], published=published)
    for article in first + second:
        _named_entity(db, article, "Панче Тошковски", EntityStatus.NEEDS_REVIEW)
        _named_entity(db, article, "Христијан Мицкоски", EntityStatus.APPROVED)

    stories = weekly.select_stories(db, country_code="mk", window=weekly.week_window())
    names = [item["name"] for item in weekly.top_names(db, stories=stories)]

    assert "Христијан Мицкоски" in names
    assert "Панче Тошковски" not in names


def test_a_name_in_only_one_story_is_not_a_name_of_the_week(db):
    """Ranked over the whole corpus the top names were an MMA fighter
    and a Formula One driver, 46 mentions each, from a sports widget in
    one portal's page furniture. Scoped to the brief's own stories they
    all tied on one, and the ordering was arbitrary."""
    published = _monday(db)
    _, first = _story(db, title="Story one", outlets=["A1on", "Sitel"], published=published)
    _, second = _story(db, title="Story two", outlets=["Kurir", "Vecer"], published=published)
    for article in first:
        _named_entity(db, article, "Only Here", EntityStatus.APPROVED)
    for article in first + second:
        _named_entity(db, article, "Runs Through", EntityStatus.APPROVED)

    stories = weekly.select_stories(db, country_code="mk", window=weekly.week_window())
    names = [item["name"] for item in weekly.top_names(db, stories=stories)]

    assert names == ["Runs Through"]


# --- storage ------------------------------------------------------------

def test_rerunning_replaces_the_week_rather_than_adding_one(db):
    _story(db, title="A story", outlets=["A1on", "Sitel"], published=_monday(db))
    db.flush()

    first = weekly.store(db, weekly.compose(db))
    second = weekly.store(db, weekly.compose(db))
    db.flush()

    assert first.id == second.id
    assert db.query(SavedBriefing).filter(
        SavedBriefing.briefing_type == weekly.BRIEFING_TYPE
    ).count() == 1


def test_the_public_brief_belongs_to_no_client(db):
    """A row with a client_id would show up in that client's own saved
    list, because every one of those queries filters on the id."""
    _story(db, title="A story", outlets=["A1on", "Sitel"], published=_monday(db))
    db.flush()
    stored = weekly.store(db, weekly.compose(db))

    assert stored.client_id is None


# --- the endpoint -------------------------------------------------------

@pytest.fixture()
def client(db):
    return TestClient(main.app)


def test_the_brief_is_readable_without_a_token(db, client):
    _story(db, title="A story", outlets=["A1on", "Sitel"], published=_monday(db))
    weekly.store(db, weekly.compose(db))
    db.commit()

    response = client.get("/api/v1/briefs/weekly")

    assert response.status_code == 200
    body = response.json()
    assert body["stories"]
    assert body["disclaimer"]


def test_an_unpublished_brief_is_a_404_not_a_composition(db, client, monkeypatch):
    """The cost guard. Composing on request would make an
    unauthenticated route a way to spend money on a model call."""
    composed = []
    monkeypatch.setattr(
        weekly, "compose",
        lambda *args, **kwargs: composed.append(1) or (_ for _ in ()).throw(AssertionError()),
    )

    response = client.get("/api/v1/briefs/weekly")

    assert response.status_code == 404
    assert composed == []


def test_composing_requires_staff(db, client):
    assert client.post("/api/v1/admin/briefs/weekly").status_code == 401


# --- the model path -----------------------------------------------------

class _Generation:
    def __init__(self, accepted, payload, reason=""):
        self.accepted = accepted
        self.payload = payload
        self.reason = reason

    def metadata(self):
        return {
            "mode": "ai" if self.accepted else "local",
            "provider": "anthropic",
            "model": "claude-sonnet-5-5",
            "grounding_validated": self.accepted,
            "reason": self.reason,
        }


class _FakeAI:
    def __init__(self, result):
        self.available = True
        self.result = result
        self.calls = []

    def generate_json(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


def test_written_prose_replaces_the_extractive_brief(db):
    _story(db, title="A story", outlets=["A1on", "Sitel"], published=_monday(db))
    db.flush()
    ai = _FakeAI(_Generation(True, {"answer": "First paragraph. [S1]\n\nSecond paragraph. [S1]"}))

    brief = weekly.compose(db, ai=ai)

    assert brief.body == ["First paragraph. [S1]", "Second paragraph. [S1]"]
    assert brief.generation["mode"] == "ai"
    # The model only ever sees labelled evidence.
    assert all(item["label"] for item in ai.calls[0]["evidence"])


def test_an_empty_answer_keeps_the_local_brief(db):
    """Accepted and blank is not an answer, and a newsletter with no
    text in it is worse than a plain one."""
    _story(db, title="A story", outlets=["A1on", "Sitel"], published=_monday(db))
    db.flush()
    ai = _FakeAI(_Generation(True, {"answer": "   "}))

    brief = weekly.compose(db, ai=ai)

    assert brief.body, "the brief lost its text"
    assert "A story" in brief.body[0]
    assert brief.generation["mode"] == "local"


def test_a_refused_generation_keeps_the_local_brief(db):
    _story(db, title="A story", outlets=["A1on", "Sitel"], published=_monday(db))
    db.flush()
    ai = _FakeAI(_Generation(False, {}, reason="No key."))

    brief = weekly.compose(db, ai=ai)

    assert "A story" in brief.body[0]
    assert brief.generation["grounding_validated"] is False


def test_no_model_is_called_when_there_is_nothing_to_write_about(db):
    """A week with no stored stories is a collection failure. Paying a
    model to say so is paying for the failure twice."""
    ai = _FakeAI(_Generation(True, {"answer": "x"}))

    brief = weekly.compose(db, ai=ai)

    assert brief.stories == []
    assert ai.calls == []
    assert "not a quiet week" in brief.opening


# --- the scheduled job --------------------------------------------------

def _scheduler_module():
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location("newsintel_scheduler", "scripts/scheduler.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["newsintel_scheduler"] = module
    spec.loader.exec_module(module)
    return module


def test_an_empty_week_publishes_nothing(db, tmp_path, monkeypatch):
    """A week with no stored stories is a collection failure. Publishing
    an empty newsletter hides it behind something that looks like a
    quiet week, and sends a blank page to every reader."""
    from src.models.database import create_all_tables, get_engine, get_session_factory

    engine = get_engine(f"sqlite:///{tmp_path / 'job.db'}")
    create_all_tables(engine)
    scheduler = _scheduler_module()
    monkeypatch.setattr(scheduler, "SessionFactory", get_session_factory(engine))

    scheduler.job_weekly_brief(country_code="mk")

    session = get_session_factory(engine)()
    try:
        assert session.query(SavedBriefing).count() == 0
    finally:
        session.close()


def test_a_week_with_stories_is_published(db, tmp_path, monkeypatch):
    from src.models.database import create_all_tables, get_engine, get_session_factory

    engine = get_engine(f"sqlite:///{tmp_path / 'job2.db'}")
    create_all_tables(engine)
    factory = get_session_factory(engine)
    seed = factory()
    _story(seed, title="A story", outlets=["A1on", "Sitel"], published=_monday(seed))
    seed.commit()
    seed.close()

    scheduler = _scheduler_module()
    monkeypatch.setattr(scheduler, "SessionFactory", factory)
    scheduler.job_weekly_brief(country_code="mk")

    session = factory()
    try:
        stored = session.query(SavedBriefing).one()
        assert stored.briefing_type == weekly.BRIEFING_TYPE
        assert stored.payload["stories"]
    finally:
        session.close()
