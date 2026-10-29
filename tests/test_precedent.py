"""Has this happened before? The answer changes the draft, so it has to be
honest about what the archive can and cannot show."""

import datetime

import pytest

from src.intelligence.response_pack import (
    PRECEDENT_LOOKBACK_DAYS,
    _allegation_precedent,
    _archive_start,
)
from src.clock import utc_now
from src.delivery.briefing_export import BriefingExportGenerator
from src.models.database import (
    Article,
    ClientWatchlistItem,
    Source,
    WatchlistItemType,
    create_all_tables,
    get_engine,
    get_session_factory,
)

TARGET = "Izet Mexhiti"
NOW = utc_now()
SINCE = NOW - datetime.timedelta(days=30)


@pytest.fixture
def db(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path / 'precedent.db'}")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def source(db):
    record = Source(
        name="Telma",
        url="https://telma.example",
        country_code="mk",
        language="mk",
    )
    db.add(record)
    db.commit()
    return record


@pytest.fixture
def item(db):
    record = ClientWatchlistItem(
        client_id=1,
        item_type=WatchlistItemType.KEYWORD,
        label=TARGET,
        value=TARGET,
    )
    db.add(record)
    db.commit()
    return record


def add_article(db, source, *, days_ago: int, text: str, name: str = "Telma") -> Article:
    """An article the keyword branch of the watchlist query will match."""
    if source.name != name:
        source = Source(
            name=name,
            url=f"https://{name.lower()}.example",
            country_code="mk",
            language="mk",
        )
        db.add(source)
        db.flush()
    when = NOW - datetime.timedelta(days=days_ago)
    article = Article(
        source_id=source.id,
        url=f"https://news.example/{name}/{days_ago}/{abs(hash(text)) % 100000}",
        title=f"{TARGET}: {text}",
        content=f"{TARGET} {text}",
        search_text=f"{TARGET} {text}",
        published_at=when,
        fetched_at=when,
        ingested_at=when,
        content_hash=f"{name}-{days_ago}-{abs(hash(text)) % 100000}",
    )
    db.add(article)
    db.commit()
    return article


def test_archive_start_is_a_datetime(db, source):
    """SQLite will hand back a string if the aggregate loses its column type."""
    assert _archive_start(db) is None

    add_article(db, source, days_ago=100, text="was accused of corruption")

    start = _archive_start(db)
    assert isinstance(start, datetime.datetime)


def test_no_detected_category_means_nothing_to_compare(db, item):
    result = _allegation_precedent(db, item, set(), {}, SINCE)

    assert result["status"] == "no_allegation"
    assert result["episodes"] == []


def test_an_earlier_episode_of_the_same_accusation_is_found(db, source, item):
    add_article(db, source, days_ago=200, text="was accused of corruption over a tender")
    add_article(db, source, days_ago=198, text="faces corruption questions", name="Sloboden")

    result = _allegation_precedent(db, item, set(), {"corruption": 3}, SINCE)

    assert result["status"] == "repeat"
    episode = result["episodes"][0]
    assert episode["category"] == "corruption"
    assert episode["article_count"] == 2
    assert episode["source_count"] == 2
    assert episode["days_since"] == 198
    assert [example["url"] for example in episode["examples"]]


def test_a_different_accusation_is_not_a_precedent(db, source, item):
    """Being in the news before is not the same as facing this accusation."""
    add_article(db, source, days_ago=200, text="was called a liar and a traitor")

    result = _allegation_precedent(db, item, set(), {"corruption": 1}, SINCE)

    assert result["episodes"] == []
    assert result["status"] in {"first_occurrence", "not_enough_history"}


def test_the_current_window_is_not_its_own_precedent(db, source, item):
    """An article inside the current window must not come back as history."""
    recent = add_article(db, source, days_ago=3, text="was accused of corruption")
    add_article(db, source, days_ago=400, text="old unrelated piece", name="Nova")

    result = _allegation_precedent(db, item, {recent.id}, {"corruption": 1}, SINCE)

    assert result["episodes"] == []


def test_an_article_in_the_window_is_excluded_even_when_not_in_the_pack(db, source, item):
    """The pack carries 8 articles; the window holds more. Date decides."""
    add_article(db, source, days_ago=10, text="was accused of corruption")

    result = _allegation_precedent(db, item, set(), {"corruption": 1}, SINCE)

    assert result["episodes"] == []


def test_a_shallow_archive_cannot_prove_a_first_occurrence(db, source, item):
    add_article(db, source, days_ago=60, text="opened a school")

    result = _allegation_precedent(db, item, set(), {"corruption": 1}, SINCE)

    assert result["status"] == "not_enough_history"
    assert "cannot be ruled out" in result["headline"]
    assert result["guidance"] == "Treat this as unknown rather than as new."


def test_an_empty_archive_is_also_not_enough_history(db, item):
    result = _allegation_precedent(db, item, set(), {"corruption": 1}, SINCE)

    assert result["status"] == "not_enough_history"
    assert result["archive_starts"] is None


def test_a_deep_archive_supports_a_first_occurrence(db, source, item):
    add_article(
        db, source,
        days_ago=PRECEDENT_LOOKBACK_DAYS + 90,
        text="opened a school",
    )

    result = _allegation_precedent(db, item, set(), {"corruption": 1}, SINCE)

    assert result["status"] == "first_occurrence"
    assert "No earlier corruption coverage" in result["headline"]


def test_episodes_are_ordered_by_weight(db, source, item):
    for index in range(3):
        add_article(
            db, source,
            days_ago=200 + index,
            text="was accused of corruption over a tender",
            name=f"Outlet{index}",
        )
    add_article(db, source, days_ago=210, text="was called a liar", name="Outlet9")

    result = _allegation_precedent(
        db, item, set(), {"corruption": 1, "personal_attack": 1}, SINCE
    )

    assert [episode["category"] for episode in result["episodes"]] == [
        "corruption", "personal_attack",
    ]


def test_the_payload_states_which_signal_it_used(db, item):
    result = _allegation_precedent(db, item, set(), {"corruption": 1}, SINCE)

    assert result["signal"] == "same_target_same_category_language"
    assert "Weaker than the attack detection" in result["basis"]
    assert result["lookback_days"] == PRECEDENT_LOOKBACK_DAYS


def test_the_pdf_carries_the_episodes_and_their_links(tmp_path):
    """The press-conference drafts were generated and never rendered once.
    A precedent nobody can read in the PDF is the same mistake."""
    generator = BriefingExportGenerator(tmp_path)

    elements = generator._precedent_section({
        "headline": "Faced corruption coverage before.",
        "guidance": "Read what was said last time.",
        "basis": "Same target, same category.",
        "episodes": [{
            "label": "corruption",
            "article_count": 2,
            "source_count": 2,
            "first_seen": "2025-04-01",
            "last_seen": "2025-04-09",
            "examples": [{
                "title": "Tender questions",
                "source_name": "Telma",
                "published_at": "2025-04-09T00:00:00",
                "url": "https://news.example/1",
            }],
        }],
    })
    rendered = " ".join(element.getPlainText() for element in elements)

    assert "Has This Happened Before" in rendered
    assert "Faced corruption coverage before." in rendered
    assert "2 articles across 2 sources" in rendered
    assert "https://news.example/1" in rendered


def test_the_pdf_section_survives_a_missing_precedent(tmp_path):
    generator = BriefingExportGenerator(tmp_path)

    rendered = " ".join(
        element.getPlainText() for element in generator._precedent_section({})
    )

    assert "No precedent search was run." in rendered
