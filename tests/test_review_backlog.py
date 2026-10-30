"""Unchecked machine judgement, measured by how wrong it is likely to be.

Detection is generous on purpose: a client is told about an attack the
moment it is detected, and a person confirms or rejects it afterwards.
The review queue is what makes that trade honest, and nothing was
applying pressure to it -- not the QA score, not the fix queue, nothing
counted it at all. A pilot could run for weeks telling a figure they
were under attack on the strength of a guess nobody had opened.
"""

import datetime

import pytest

from src.intelligence.review_backlog import (
    BACKLOG_FAIL,
    BACKLOG_WARN,
    SHAKY_CONFIDENCE,
    STALE_REVIEW_DAYS,
    build_attack_review_backlog,
)

NOW = datetime.datetime(2026, 10, 30, 12, 0, 0)


def candidate(confidence=0.9, days_old=0, status="unreviewed", client_id=1, **extra):
    row = {
        "review_status": status,
        "client_id": client_id,
        "client_name": f"Client {client_id}",
        "watchlist_item_id": 1,
        "article_id": extra.pop("article_id", 1),
        "title": "Headline",
        "url": "https://news.test/a",
        "source_name": "Telma",
        "published_at": (NOW - datetime.timedelta(days=days_old)).isoformat(),
        "attacker": "Venko Filipce",
        "target": "Hristijan Mickoski",
        "confidence": confidence,
    }
    row.update(extra)
    return row


def build(*candidates):
    return build_attack_review_backlog(list(candidates), NOW)


def test_an_empty_queue_passes():
    result = build(candidate(status="confirmed"), candidate(status="rejected"))

    assert result["unreviewed"] == 0
    assert result["status"] == "pass"
    assert result["headline"] == "Every detected attack has been reviewed."


def test_only_unreviewed_rows_count():
    result = build(
        candidate(status="confirmed"), candidate(status="rejected"),
        candidate(status="corrected"), candidate(status="unreviewed"),
    )

    assert result["unreviewed"] == 1


def test_a_shaky_detection_is_flagged_even_when_the_queue_is_short():
    """One guess the model was unsure about is worse than ten it was
    confident about, because that is the one telling a client something
    untrue right now."""
    result = build(candidate(confidence=SHAKY_CONFIDENCE - 0.1))

    assert result["shaky_unreviewed"] == 1
    assert result["status"] == "warn"


def test_a_confident_detection_alone_does_not_raise_an_alarm():
    result = build(candidate(confidence=0.95))

    assert result["shaky_unreviewed"] == 0
    assert result["status"] == "pass"


def test_a_shaky_detection_left_for_days_fails():
    """It has been on someone's dashboard the whole time."""
    result = build(candidate(confidence=0.5, days_old=STALE_REVIEW_DAYS + 1))

    assert result["status"] == "fail"
    assert result["oldest_unreviewed_days"] == STALE_REVIEW_DAYS + 1


def test_a_confident_detection_left_for_days_is_not_a_failure():
    """Probably right, so it can wait for someone to get to it."""
    result = build(candidate(confidence=0.95, days_old=STALE_REVIEW_DAYS + 5))

    assert result["status"] == "pass"


def test_a_large_backlog_fails_on_volume_alone():
    result = build(*[candidate(confidence=0.95, article_id=i) for i in range(BACKLOG_FAIL)])

    assert result["status"] == "fail"


def test_a_medium_backlog_warns():
    result = build(*[candidate(confidence=0.95, article_id=i) for i in range(BACKLOG_WARN)])

    assert result["status"] == "warn"


def test_breadth_is_counted_in_clients_not_rows():
    result = build(
        candidate(client_id=1, article_id=1), candidate(client_id=1, article_id=2),
        candidate(client_id=2, article_id=3),
    )

    assert result["unreviewed"] == 3
    assert result["clients_affected"] == 2


def test_the_headline_says_who_is_seeing_what():
    result = build(
        candidate(confidence=0.5, days_old=4, client_id=1, article_id=1),
        candidate(confidence=0.95, client_id=2, article_id=2),
    )

    assert "2 detected attack(s) are being shown to 2 client(s) unreviewed" in result["headline"]
    assert "1 of them below 70% confidence" in result["headline"]
    assert "the oldest for 4 days" in result["headline"]


def test_the_worst_row_is_the_shakiest_then_the_oldest():
    result = build(
        candidate(confidence=0.9, days_old=10, article_id=1),
        candidate(confidence=0.4, days_old=1, article_id=2),
        candidate(confidence=0.4, days_old=9, article_id=3),
    )

    assert [row["article_id"] for row in result["worst"]][:2] == [3, 2]


def test_the_worst_list_carries_what_an_operator_needs_to_decide():
    result = build(candidate(confidence=0.4, days_old=2))
    row = result["worst"][0]

    assert row["client_name"] == "Client 1"
    assert row["attacker"] == "Venko Filipce"
    assert row["target"] == "Hristijan Mickoski"
    assert row["age_days"] == 2
    assert row["url"]


def test_a_missing_date_is_not_an_age_of_zero():
    """Treating unknown as fresh would hide the oldest item in the queue."""
    result = build(candidate(published_at=None), candidate(days_old=5, article_id=2))

    assert result["oldest_unreviewed_days"] == 5


def test_an_unparseable_date_does_not_crash_the_report():
    result = build(candidate(published_at="not a date"))

    assert result["unreviewed"] == 1
    assert result["oldest_unreviewed_days"] is None


def test_a_row_with_no_review_status_counts_as_unreviewed():
    """Absence of a decision is not a decision."""
    result = build_attack_review_backlog([{"client_id": 1, "confidence": 0.9}], NOW)

    assert result["unreviewed"] == 1


def test_the_note_explains_why_low_confidence_is_the_risk():
    assert "most likely to be wrong" in build()["note"]


class TestItReachesTheScreensThatMatter:
    """Measuring the backlog is only useful if it shows up where work is
    picked up. It was on one admin panel nobody had to open."""

    @pytest.fixture(scope="class")
    def api(self, tmp_path_factory):
        from fastapi.testclient import TestClient
        from config import settings
        from src.api import main

        url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'backlog_api.db'}"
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
                email="qa@example.com", name="QA",
                password_hash=main._hash_password("Str0ng-Passw0rd!"),
                role=UserRole.ADMIN,
            ))
            session.commit()
        finally:
            session.close()
        login = api.post("/api/v1/auth/login", json={
            "email": "qa@example.com", "password": "Str0ng-Passw0rd!",
        })
        assert login.status_code == 200, login.text
        return login.json()["access_token"]

    @pytest.fixture(scope="class")
    def world(self, api, staff):
        import datetime as dt

        from src.clock import utc_now
        from src.api import main
        from src.models.database import (
            Article, Client, ClientType, ClientWatchlistItem, Entity, EntityMention,
            EntityStatus, EntityType, Source, SubscriptionPlan, WatchlistItemType,
        )

        session = main.SessionFactory()
        try:
            source = Source(name="Telma", url="https://telma.test", country_code="mk",
                            language="mk", source_type="news", reliability_score=0.8)
            session.add(source)
            session.flush()
            target = Entity(name="Hristijan Mickoski", canonical_name="Hristijan Mickoski",
                            entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
                            total_mentions=9, search_text="hristijan mickoski")
            attacker = Entity(name="Venko Filipce", canonical_name="Venko Filipce",
                              entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
                              total_mentions=9, search_text="venko filipce")
            session.add_all([target, attacker])
            session.flush()
            client = Client(name="Mickoski Office", email="office@example.com",
                            client_type=ClientType.POLITICAL_FIGURE,
                            plan=SubscriptionPlan.PRO, country_code="mk", is_active=True)
            session.add(client)
            session.flush()
            session.add(ClientWatchlistItem(
                client_id=client.id, item_type=WatchlistItemType.ENTITY,
                label="Hristijan Mickoski", value="Hristijan Mickoski",
                entity_id=target.id, response_assist_enabled=True, priority=1,
            ))
            when = utc_now() - dt.timedelta(days=2)
            article = Article(
                source_id=source.id, url="https://telma.test/attack",
                title="Filipce accused Mickoski of corruption",
                content="Venko Filipce accused Hristijan Mickoski of corruption in office.",
                search_text="filipce mickoski corruption",
                published_at=when, fetched_at=when, ingested_at=when,
                content_hash="backlog-1", language="mk", ingestion_method="rss",
            )
            session.add(article)
            session.flush()
            for entity in (target, attacker):
                session.add(EntityMention(article_id=article.id, entity_id=entity.id,
                                          mention_count=1))
            session.commit()
        finally:
            session.close()
        return True

    def _get(self, api, staff, path):
        response = api.get(path, headers={"Authorization": f"Bearer {staff}"})
        assert response.status_code == 200, response.text
        return response.json()

    def test_the_qa_score_now_has_an_attack_review_check(self, api, staff, world):
        body = self._get(api, staff, "/api/v1/admin/intelligence-qa?country_code=mk")
        check = [item for item in body["checks"] if item["key"] == "attack_review"]

        assert check, [item["key"] for item in body["checks"]]
        assert "unreviewed" in check[0]["detail"]

    def test_the_qa_score_now_has_a_search_index_check(self, api, staff, world):
        body = self._get(api, staff, "/api/v1/admin/intelligence-qa?country_code=mk")

        assert [item for item in body["checks"] if item["key"] == "search_index"]

    def test_unreviewed_detections_reach_the_operator_fix_queue(self, api, staff, world):
        """This is where work actually gets picked up."""
        body = self._get(api, staff, "/api/v1/admin/ops/fix-queue?country_code=mk&limit=25")
        rows = [item for item in body["items"] if item["area"] == "attack_review"]

        assert rows, {item["area"] for item in body["items"]}
        assert "being shown to the client either way" in rows[0]["suggested_action"]
        assert rows[0]["article_id"]

    def test_reviewing_the_detection_clears_it_from_both(self, api, staff, world):
        queue = self._get(api, staff, "/api/v1/admin/attacks/review?country_code=mk&status=all")
        candidate = queue["candidates"][0]
        reviewed = api.put(
            f"/api/v1/admin/attacks/review/{candidate['watchlist_item_id']}/{candidate['article_id']}",
            json={"status": "confirmed", "notes": "checked"},
            headers={"Authorization": f"Bearer {staff}"},
        )
        assert reviewed.status_code == 200, reviewed.text

        qa = self._get(api, staff, "/api/v1/admin/intelligence-qa?country_code=mk")
        fixes = self._get(api, staff, "/api/v1/admin/ops/fix-queue?country_code=mk&limit=25")
        check = [item for item in qa["checks"] if item["key"] == "attack_review"][0]

        assert check["status"] == "pass"
        assert not [item for item in fixes["items"] if item["area"] == "attack_review"]
