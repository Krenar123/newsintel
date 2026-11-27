"""Has this come up before -- and the three different answers to it.

The product's own client screen offers "Has this come up before?" as a
starter question, and until now the chat answered it with a lexical
search over recent articles: a search for the words of the question,
not for an earlier occurrence of anything. On a real corpus it
returned a Formula One story to a political figure, because a question
with no content words retrieves noise and the noise then chose the
subject.

Three answers have to stay apart, and only two of them are facts about
the world:

  yes, here it is, dated and linked;
  no, nothing like it is stored, and the archive is deep enough for
  that to mean something;
  we cannot see that far back.

A client who says "this is the first time" when the third is true has
said something untrue in public, which is the failure this module
exists to prevent.
"""

import datetime

import pytest

from src.clock import utc_now
from src.intelligence import precedent
from src.models.database import (
    Article,
    Entity,
    EntityMention,
    EntityStatus,
    EntityType,
    Source,
    StoryCluster,
    StoryClusterArticle,
    create_all_tables,
    get_engine,
    get_session_factory,
)


@pytest.fixture()
def db(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path / 'precedent.db'}")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    yield session
    session.close()


def _source(db, name):
    url = f"https://{name.lower().replace(' ', '')}.example"
    existing = db.query(Source).filter(Source.url == url).first()
    if existing:
        return existing
    source = Source(name=name, url=url, country_code="mk", language="mk",
                    reliability_score=0.8)
    db.add(source)
    db.flush()
    return source


def _entity(db, name, status=EntityStatus.APPROVED):
    entity = Entity(name=name, canonical_name=name.lower(),
                    entity_type=EntityType.PERSON, status=status)
    db.add(entity)
    db.flush()
    return entity


def _episode(db, entity, *, title, days_ago, outlets, text=""):
    published = utc_now() - datetime.timedelta(days=days_ago)
    cluster = StoryCluster(
        country_code="mk", title=title, canonical_key=title[:80],
        status="multi_source" if len(outlets) > 1 else "single_source",
        article_count=len(outlets), source_count=len(outlets),
        average_reliability=0.8,
        first_published_at=published, last_published_at=published,
    )
    db.add(cluster)
    db.flush()
    for index, outlet in enumerate(outlets):
        source = _source(db, outlet)
        article = Article(
            source_id=source.id, title=title, content=text or title,
            url=f"{source.url}/{cluster.id}-{index}",
            content_hash=f"h-{cluster.id}-{index}", language="mk",
            published_at=published,
        )
        db.add(article)
        db.flush()
        db.add(StoryClusterArticle(cluster_id=cluster.id, article_id=article.id,
                                   source_id=source.id))
        db.add(EntityMention(entity_id=entity.id, article_id=article.id,
                             context_snippet=title))
    db.flush()
    return cluster


# Macedonian corruption language, which is what the category detector reads.
CORRUPTION = "Обвинет за корупција и поткуп во јавна набавка."
COMPETENCE = "Критики за неспособност и лошо управување."


# --- the three answers --------------------------------------------------

def test_an_earlier_case_is_returned_dated_and_linked(db):
    entity = _entity(db, "Izet Mexhiti")
    _episode(db, entity, title="Обвинувања за корупција", days_ago=400,
             outlets=["A1on", "Sitel", "Kurir"], text=CORRUPTION)

    result = precedent.search(db, entity=entity, subject="корупција",
                              categories=["corruption"])

    assert result["status"] == "precedent_found"
    episode = result["episodes"][0]
    assert episode["days_ago"] >= 365
    assert episode["lead_url"]
    assert "corruption" in episode["categories"]
    assert result["signal"] == "same_accusation_category"


def test_nothing_stored_is_not_said_unless_the_archive_is_deep(db):
    """The answer that matters. A two-day archive cannot tell a first
    occurrence from the edge of what was collected."""
    entity = _entity(db, "New Name")
    _episode(db, entity, title="Прва вест", days_ago=2, outlets=["A1on"])

    result = precedent.search(db, entity=entity, subject="корупција",
                              categories=["corruption"])

    assert result["status"] == "archive_too_shallow"
    assert "Do not say this is the first time" in result["guidance"]


def test_a_deep_archive_with_no_match_says_so(db):
    """It also needs coverage *before* the name appears. Where a name's
    history starts where the whole archive starts, anything earlier is
    outside what was ever collected rather than absent from it, and
    entity_history refuses the claim -- correctly."""
    entity = _entity(db, "Long Watched")
    _episode(db, _entity(db, "Someone Else"), title="Постара вест",
             days_ago=1200, outlets=["A1on"])
    _episode(db, entity, title="Стара вест", days_ago=800, outlets=["A1on", "Sitel"],
             text=COMPETENCE)
    _episode(db, entity, title="Понова вест", days_ago=30, outlets=["Kurir"],
             text=COMPETENCE)

    result = precedent.search(db, entity=entity, subject="корупција",
                              categories=["corruption"])

    assert result["status"] == "no_precedent"
    assert result["episodes"] == []
    assert "not 'this has never happened'" in result["guidance"]


# --- what counts as a precedent ----------------------------------------

def test_this_weeks_story_is_not_its_own_precedent(db):
    """Without a gap the search returns whatever part of today's story
    the clusterer put in a second cluster, and every allegation is
    reported as having happened before -- namely now."""
    entity = _entity(db, "Today Subject")
    _episode(db, entity, title="Денешна вест", days_ago=1,
             outlets=["A1on", "Sitel", "Kurir"], text=CORRUPTION)
    _episode(db, entity, title="Стара вест", days_ago=700, outlets=["Vecer"],
             text=COMPETENCE)

    result = precedent.search(db, entity=entity, subject="корупција",
                              categories=["corruption"])

    titles = [episode["title"] for episode in result["episodes"]]
    assert "Денешна вест" not in titles


def test_an_open_question_returns_earlier_coverage_and_says_it_is_loose(db):
    """"Has this come up before?" names no allegation. Returning nothing
    because the question was vague reads as "no, never"."""
    entity = _entity(db, "Open Subject")
    _episode(db, entity, title="Нешто друго", days_ago=500, outlets=["A1on", "Sitel"])

    result = precedent.search(db, entity=entity, subject="Has this come up before?")

    assert result["status"] == "precedent_found"
    assert result["match_is_loose"] is True
    assert precedent.LOOSE_MATCH_NOTE in result["guidance"]
    assert result["signal"] == "any_earlier_coverage"


def test_a_named_allegation_does_not_fall_back_to_anything_earlier(db):
    """The loose match is for an open question only. Asked about
    corruption, unrelated episodes are not an answer."""
    entity = _entity(db, "Specific Subject")
    _episode(db, entity, title="Спортска вест", days_ago=500, outlets=["A1on", "Sitel"])

    result = precedent.search(db, entity=entity, subject="корупција",
                              categories=["corruption"])

    assert result["episodes"] == []
    assert result["match_is_loose"] is False


def test_spread_outranks_recency(db):
    """One portal repeating itself is not a precedent; four outlets is."""
    entity = _entity(db, "Ranked Subject")
    _episode(db, entity, title="Еден портал", days_ago=60, outlets=["A1on"],
             text=CORRUPTION)
    _episode(db, entity, title="Четири портали", days_ago=600,
             outlets=["Sitel", "Kurir", "Vecer", "Press24"], text=CORRUPTION)

    result = precedent.search(db, entity=entity, subject="корупција",
                              categories=["corruption"])

    assert result["episodes"][0]["title"] == "Четири портали"


def test_a_single_outlet_episode_says_it_was_never_corroborated(db):
    entity = _entity(db, "Thin Subject")
    _episode(db, entity, title="Еден портал", days_ago=600, outlets=["A1on"],
             text=CORRUPTION)

    result = precedent.search(db, entity=entity, subject="корупција",
                              categories=["corruption"])

    assert "never corroborated" in result["episodes"][0]["spread"]


def test_a_hit_inside_a_shallow_archive_is_not_called_a_pattern(db):
    """One episode in a thin archive, counted, reads as a pattern."""
    entity = _entity(db, "Thin Archive")
    _episode(db, entity, title="Една вест", days_ago=20, outlets=["A1on", "Sitel"],
             text=CORRUPTION)

    result = precedent.search(db, entity=entity, subject="корупција",
                              categories=["corruption"])

    if result["status"] == "precedent_found":
        assert result["archive_is_shallow"] is True
        assert "not evidence of a pattern" in result["headline"]


# --- the chat route -----------------------------------------------------

from src.api.main import _chat_history_subject, _client_chat_mode  # noqa: E402
from src.models.database import Client, ClientType, ClientWatchlistItem, SubscriptionPlan, WatchlistItemType  # noqa: E402


@pytest.mark.parametrize("question", [
    "Has this come up before?",
    "Has he been accused of this before?",
    "What is the history here?",
    "Is there a precedent for this?",
    "Дали се случило порано?",
    "Каква е историјата на ова?",
])
def test_a_history_question_is_routed_to_history(question):
    assert _client_chat_mode(question, "auto") == "history"


@pytest.mark.parametrize("question,expected", [
    # The change list owns "претходн"; a week-on-week comparison is not
    # a history question and must not be stolen by one.
    ("How does this compare with the previous period?", "change"),
    ("What changed since last week?", "change"),
    ("Who is criticizing me?", "attacks"),
    ("What is the latest?", "latest"),
])
def test_the_neighbouring_modes_keep_their_questions(question, expected):
    assert _client_chat_mode(question, "auto") == expected


def _client(db, name="Demo Client"):
    client = Client(
        name=name, email=f"{name.lower().replace(' ', '')}@example.com",
        client_type=ClientType.POLITICAL_FIGURE, plan=SubscriptionPlan.BASIC,
        country_code="mk", language="mk",
    )
    db.add(client)
    db.flush()
    return client


def test_the_subject_comes_from_the_registry_not_the_retriever(db):
    """"Владата" is the Government, and the registry is the thing that
    knows it. A substring check against canonical names does not, so a
    question asked the way a Macedonian speaker asks it found no
    subject and fell through to whatever retrieval had returned."""
    client = _client(db)
    entity = _entity(db, "Влада на Република Северна Македонија")

    found = _chat_history_subject(
        db, client, [], [], question="Дали Владата била критикувана порано?",
    )

    assert found is not None and found.id == entity.id


def test_a_retrieved_entity_the_question_never_named_is_not_the_subject(db):
    """A question with no content words retrieves noise, and the noise
    was choosing the subject: a political figure asking "has this come
    up before" was given the history of Ferrari."""
    client = _client(db)
    noise = _entity(db, "Ферари")

    found = _chat_history_subject(
        db, client, [], [{"entity_id": noise.id}], question="Has this come up before?",
    )

    assert found is None


def test_the_longest_name_the_question_contains_wins(db):
    """"Влада на Република Северна Македонија" contains "Северна
    Македонија", so the shorter one matched first and the answer was
    about the country when the question was about the government.

    Asserted on names the registry does not hold, so that the
    registry lookup above does not answer first and leave this
    checking nothing -- which is what a first version of it did.
    """
    client = _client(db)
    short = _entity(db, "Агенција за млади")
    full = _entity(db, "Агенција за млади и спорт")

    found = _chat_history_subject(
        db, client, [],
        [{"entity_id": short.id}, {"entity_id": full.id}],
        question="Has Агенција за млади и спорт done this before?",
    )

    assert found.id == full.id


def test_a_topic_watchlist_is_not_a_name(db):
    """A topic item is a subject area -- "EU path and constitutional
    changes" expands to ЕУ, Европска Унија, уставни измени -- and the
    first registry hit from that bag is a guess. A party war room
    asking "has this come up before" was told the history of the
    European Union."""
    client = _client(db)
    _entity(db, "Европска Унија")
    topic = ClientWatchlistItem(
        client_id=client.id, item_type=WatchlistItemType.TOPIC,
        label="EU path", value="ЕУ, Европска Унија, уставни измени", priority=1,
    )
    db.add(topic)
    db.flush()

    found = _chat_history_subject(
        db, client, [topic], [], question="Has this come up before?",
    )

    assert found is None


def test_an_unreviewed_name_is_never_the_subject(db):
    """A history attached to the wrong person is worse than none, and
    an unreviewed name is one the extractor proposed and nobody
    checked."""
    client = _client(db)
    unreviewed = _entity(db, "Панче Тошковски", status=EntityStatus.NEEDS_REVIEW)

    found = _chat_history_subject(
        db, client, [], [{"entity_id": unreviewed.id}],
        question="Has Панче Тошковски done this before?",
    )

    assert found is None


# --- offices in the answer ---------------------------------------------

from src.api.main import _client_chat_answer  # noqa: E402


def _answer(**overrides) -> str:
    from src.models.database import ClientType, SubscriptionPlan

    class StubClient:
        name = "Demo Client"
        client_type = ClientType.POLITICAL_FIGURE
        plan = SubscriptionPlan.BASIC

    kwargs = dict(
        client=StubClient(), question="Has this come up before?", mode="history",
        articles=[], risk_items=[], source_counts=[], matched_entities=[],
        citations=[], legal_context=[],
        precedent_result={
            "entity_name": "Артан Груби",
            "headline": "2 earlier episode(s) stored.",
            "guidance": "Read the linked episodes before using them.",
            "episodes": [],
            "archive": {"note": ""},
        },
    )
    kwargs.update(overrides)
    return _client_chat_answer(**kwargs)


def test_the_history_answer_says_what_office_the_subject_held():
    """The owner's example turns on it: an allegation about something
    somebody did in an institution is a different thing when the
    product can say they ran it."""
    answer = _answer(office_result={
        "roles_held": 1, "dated": 1, "undated": 0, "current": [],
        "history": [{
            "role": "пратеник во Собранието",
            "started_on": "2016-12-30", "ended_on": "2020-08-04",
            "source_kind": "wikidata",
            "source_url": "https://www.wikidata.org/wiki/Q1",
        }],
        "note": "",
    })

    assert "пратеник во Собранието" in answer
    assert "2016-12-30" in answer
    assert "2020-08-04" in answer


def test_an_undated_office_is_not_given_a_date_in_the_answer():
    """It would be the product's sentence, not the source's."""
    answer = _answer(office_result={
        "roles_held": 1, "dated": 0, "undated": 1, "current": [],
        "history": [{
            "role": "Министер за образование",
            "started_on": None, "ended_on": None,
            "source_kind": "wikidata",
            "source_url": "https://www.wikidata.org/wiki/Q1",
        }],
        "note": "1 of these carry no dates in the source, so they say the "
                "office was held and not when.",
    })

    assert "held Министер за образование from" not in answer
    assert "no dates in the source" in answer


def test_the_answer_survives_a_subject_with_no_offices():
    answer = _answer(office_result={
        "roles_held": 0, "dated": 0, "undated": 0, "current": [],
        "history": [], "note": "",
    })

    assert "2 earlier episode(s) stored." in answer
