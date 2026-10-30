"""Where the product's memory of a name actually ends.

The dossier is that memory, and it was writing cheques the archive
could not cash: "in the last 90 days the dossier found 4 usable
articles" reads as a finding about ninety days whether or not anything
was stored for eighty of them. The response pack already drew that line
for a single allegation; the dossier, the screen people read first,
did not draw it at all.

A figure about to speak needs the difference between "no, it has not
happened before" and "we cannot see that far". Only one is a fact.
"""

import datetime

import pytest

from src.intelligence.entity_history import (
    DEEP_MONTHS,
    SHALLOW_MONTHS,
    SPARSE_YEAR,
    build_entity_history,
)

NOW = datetime.datetime(2026, 10, 30, 12, 0, 0)


def months_ago(months: int, day: int = 15) -> datetime.datetime:
    year = NOW.year - (months // 12)
    month = NOW.month - (months % 12)
    if month <= 0:
        year -= 1
        month += 12
    return datetime.datetime(year, month, day)


def build(dates, corpus_start=None):
    return build_entity_history(dates, NOW, corpus_start)


def test_a_name_with_nothing_stored_says_so():
    result = build([])

    assert result["depth"] == "none"
    assert result["mentions_held"] == 0
    assert result["can_support_first_time_claim"] is False
    assert "cannot support any statement" in result["first_time_reason"]


def test_a_recent_name_cannot_support_a_first_time_claim():
    """Too recent to tell a first occurrence from the edge of the
    archive -- which is the whole distinction."""
    result = build([months_ago(2), months_ago(1)])

    assert result["depth"] == "shallow"
    assert result["can_support_first_time_claim"] is False
    assert "too recent" in result["first_time_reason"]


def test_a_name_held_as_long_as_the_whole_archive_cannot_either():
    """Its coverage starts where collection starts, so anything earlier
    was never gathered rather than absent."""
    start = months_ago(DEEP_MONTHS + 6)
    result = build([start, months_ago(1)], corpus_start=start)

    assert result["can_support_first_time_claim"] is False
    assert "where the whole archive starts" in result["first_time_reason"]


def test_a_name_with_archive_behind_it_can_support_the_weaker_claim():
    result = build(
        [months_ago(DEEP_MONTHS), months_ago(1)],
        corpus_start=months_ago(DEEP_MONTHS + 24),
    )

    assert result["can_support_first_time_claim"] is True
    assert "statement about stored coverage, not about what happened" in result["first_time_reason"]


@pytest.mark.parametrize("months,depth", [
    (1, "shallow"),
    (SHALLOW_MONTHS - 1, "shallow"),
    (SHALLOW_MONTHS, "partial"),
    (DEEP_MONTHS - 1, "partial"),
    (DEEP_MONTHS, "deep"),
])
def test_depth_follows_how_far_back_coverage_starts(months, depth):
    result = build([months_ago(months), months_ago(0)])

    assert result["depth"] == depth


def test_years_are_reported_across_the_whole_span():
    result = build([
        datetime.datetime(2023, 5, 1), datetime.datetime(2024, 2, 1),
        datetime.datetime(2026, 1, 1),
    ])

    assert [row["year"] for row in result["by_year"]] == [2023, 2024, 2025, 2026]


def test_a_year_with_no_coverage_inside_the_span_is_reported_as_thin():
    """Absence has to be visible, or someone reads it as a quiet year."""
    result = build([
        datetime.datetime(2023, 5, 1), datetime.datetime(2023, 6, 1),
        datetime.datetime(2023, 7, 1), datetime.datetime(2026, 1, 1),
    ])

    assert 2024 in result["sparse_years"]
    assert 2025 in result["sparse_years"]
    assert 2023 not in result["sparse_years"]


def test_an_interior_year_just_below_the_threshold_counts_as_thin():
    dates = [
        datetime.datetime(2023, 6, 1),
        *[datetime.datetime(2024, month, 1) for month in range(1, SPARSE_YEAR)],
        datetime.datetime(2025, 6, 1),
    ]
    result = build(dates)

    assert 2024 in result["sparse_years"]


def test_the_first_and_last_year_are_never_called_thin():
    """Coverage began and ended inside them, so being thin there says
    nothing about the record. Flagging them made a single stored mention
    report itself as a gap in its own range."""
    result = build([datetime.datetime(2024, 12, 1), datetime.datetime(2026, 1, 1)])

    assert result["sparse_years"] == [2025]


def test_the_headline_gives_the_span_and_flags_the_holes():
    result = build([
        datetime.datetime(2023, 5, 1), datetime.datetime(2026, 1, 20),
    ])

    assert "2 stored mention(s) spanning 2023-05-01 to 2026-01-20" in result["headline"]
    assert "thin year(s) inside that range" in result["headline"]


def test_a_single_day_of_coverage_does_not_read_as_a_range():
    result = build([datetime.datetime(2026, 1, 20)])

    assert "spanning 2026-01-20." in result["headline"]


def test_missing_dates_are_dropped_rather_than_counted():
    result = build([None, datetime.datetime(2026, 1, 20), None])

    assert result["mentions_held"] == 1


def test_the_note_separates_the_archive_from_reality():
    note = build([])["note"]

    assert "not what happened" in note
    assert "not the same as nothing having occurred" in note


class TestThroughTheDossier:
    """The dossier is where this matters: it is the screen people read
    before they speak."""

    @pytest.fixture(scope="class")
    def api(self, tmp_path_factory):
        from fastapi.testclient import TestClient
        from config import settings
        from src.api import main

        url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'history.db'}"
        original = settings.database_url
        settings.database_url = url
        with TestClient(main.app) as client:
            yield client
        settings.database_url = original

    @pytest.fixture(scope="class")
    def staff(self, api):
        from src.api import main
        from src.models.database import User, UserRole

        session = main.SessionFactory()
        try:
            session.add(User(
                email="hist@example.com", name="Hist",
                password_hash=main._hash_password("Str0ng-Passw0rd!"),
                role=UserRole.ADMIN,
            ))
            session.commit()
        finally:
            session.close()
        login = api.post("/api/v1/auth/login", json={
            "email": "hist@example.com", "password": "Str0ng-Passw0rd!",
        })
        assert login.status_code == 200, login.text
        return login.json()["access_token"]

    @pytest.fixture(scope="class")
    def entity_id(self, api):
        """One name with two months of coverage, nothing older."""
        import datetime as dt

        from src.clock import utc_now
        from src.api import main
        from src.models.database import (
            Article, Entity, EntityMention, EntityStatus, EntityType, Source,
        )

        session = main.SessionFactory()
        try:
            source = Source(name="Telma", url="https://telma.test", country_code="mk",
                            language="mk", source_type="news", reliability_score=0.8)
            session.add(source)
            session.flush()
            entity = Entity(name="Hristijan Mickoski", canonical_name="Hristijan Mickoski",
                            entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
                            total_mentions=3, search_text="hristijan mickoski")
            session.add(entity)
            session.flush()
            for index, days_ago in enumerate((5, 30, 55)):
                when = utc_now() - dt.timedelta(days=days_ago)
                article = Article(
                    source_id=source.id, url=f"https://telma.test/h{index}",
                    title="Mickoski in the news",
                    content="Hristijan Mickoski was mentioned in reporting. " * 10,
                    search_text="mickoski", published_at=when, fetched_at=when,
                    ingested_at=when, content_hash=f"hist-{index}",
                    language="mk", ingestion_method="rss",
                )
                session.add(article)
                session.flush()
                session.add(EntityMention(article_id=article.id, entity_id=entity.id,
                                          mention_count=1))
            session.commit()
            return entity.id
        finally:
            session.close()

    def _dossier(self, api, staff, entity_id, days=90):
        response = api.get(
            f"/api/v1/entities/{entity_id}/briefing?days={days}",
            headers={"Authorization": f"Bearer {staff}"},
        )
        assert response.status_code == 200, response.text
        return response.json()

    def test_the_dossier_reports_what_it_holds(self, api, staff, entity_id):
        body = self._dossier(api, staff, entity_id)

        assert body["history"]["mentions_held"] == 3
        assert body["history"]["depth"] in {"shallow", "partial"}

    @pytest.mark.parametrize("days", [365, 90])
    def test_a_window_longer_than_the_record_says_so(self, api, staff, entity_id, days):
        """Two months of coverage asked about over a year must not read
        as a finding about a year. Measuring the record in whole months
        rounded this to zero and then reported full coverage -- the
        opposite of the truth at the one point it matters most."""
        body = self._dossier(api, staff, entity_id, days=days)

        assert "longer than the record" in body["summary"]
        assert "covers this name for the whole window" not in body["summary"]

    def test_a_window_inside_the_record_is_not_flagged(self, api, staff, entity_id):
        body = self._dossier(api, staff, entity_id, days=7)

        assert "covers this name for the whole window" in body["summary"]

    def test_the_dossier_refuses_to_back_a_first_time_claim_on_thin_data(self, api, staff, entity_id):
        body = self._dossier(api, staff, entity_id)

        assert body["history"]["can_support_first_time_claim"] is False
        assert body["history"]["first_time_reason"]

    def test_an_entity_with_no_stored_mentions_is_not_an_error(self, api, staff):
        from src.api import main
        from src.models.database import Entity, EntityStatus, EntityType

        session = main.SessionFactory()
        try:
            entity = Entity(name="Unseen Person", canonical_name="Unseen Person",
                            entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
                            total_mentions=0, search_text="unseen person")
            session.add(entity)
            session.commit()
            unseen = entity.id
        finally:
            session.close()

        body = self._dossier(api, staff, unseen)

        assert body["history"]["depth"] == "none"
        assert body["history"]["mentions_held"] == 0


@pytest.mark.parametrize("days_ago,expected", [
    (12, "12 day(s) ago"),
    (70, "2 month(s) ago"),
])
def test_a_sub_month_record_is_described_in_days(days_ago, expected):
    """"Starts 0 month(s) ago" is the wrong sentence in the one place
    this feature exists to be precise about."""
    result = build([NOW - datetime.timedelta(days=days_ago), NOW])

    assert expected in result["first_time_reason"]
