"""Walking the operator's side of the product.

The attack review queue is where a human decides whether a detected
accusation against a named person is real before a client ever sees
it. Its header said "0 unreviewed" and its Unreviewed tile said "0 --
needs decision", above five rows waiting for exactly that decision:
the stored column's default is "pending", which is not one of the
four words the summary, the sort and the filter know, so a row in
the schema's own default state was counted as nothing and could not
be reached by filtering for work to do.

Two numbers for one thing kept landing side by side on the overview.
"Caught up" -- the signal that says duplicate stopping is working --
was counted off the stored status by one endpoint and off the
stopped_early flag by the other, and the page showed 0 beside 1.
"Needs attention" was computed twice from two different status
lists.

The fix queue's badge counted the page rather than the backlog, so
it read "25 queued" with forty items waiting and did not move as the
operator cleared them. Its only P0 told them to go and debug a
source they had switched off weeks earlier, because the stat row
records what the last crawl did and nothing joined it to the table
that says whether anyone still wants it crawled.

And the article quality check names what is wrong -- homepage_title,
low_word_count -- then threw the name away and wrote
"content_quality", so seven captures of one portal's homepage
arrived in the queue reading identically to a thin but real report.
"""

import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.clock import utc_now
from src.api import main
from src.api.main import _apply_attack_review, _is_caught_up_source, _review_status
from src.processing.entities import EntityExtractor
from src.search.client_articles import stored_article_quality_reasons
from src.search.normalization import search_blob
from src.models.database import (
    Article,
    AttackReview,
    Client,
    ClientType,
    ClientWatchlistItem,
    Entity,
    EntityMention,
    EntityStatus,
    EntityType,
    IngestionRun,
    IngestionSourceStat,
    Source,
    SubscriptionPlan,
    User,
    UserRole,
    WatchlistItemType,
)

PASSWORD = "Str0ng-Passw0rd!"


# ---------------------------------------------------------------- units


class TestOneVocabularyForTheReviewQueue:
    def test_the_stored_default_is_work_to_do(self):
        """The column defaults to "pending" and the queue speaks in
        "unreviewed". A row in the default state was counted as
        neither, so the summary reported nothing to decide."""
        review = SimpleNamespace(id=1, status="pending", notes=None)

        result = _apply_attack_review({"is_attack": True}, review)

        assert result["review_status"] == "unreviewed"

    def test_an_unknown_value_is_also_work_to_do(self):
        assert _review_status("something_else") == "unreviewed"
        assert _review_status(None) == "unreviewed"

    def test_the_decided_states_are_left_alone(self):
        """The easy way to break the fix above is to flatten
        everything into unreviewed."""
        for status in ("confirmed", "rejected", "corrected"):
            assert _review_status(status) == status

    def test_a_rejected_review_still_hides_the_relation(self):
        review = SimpleNamespace(id=2, status="rejected", notes=None)

        result = _apply_attack_review(
            {"is_attack": True, "attacker": "SDSM", "categories": ["competence"]},
            review,
        )

        assert result["is_attack"] is False
        assert result["attacker"] is None


class TestOneDefinitionOfCaughtUp:
    def test_either_spelling_counts(self):
        """One endpoint read the status column, the other the flag,
        and both numbers reach the same screen."""
        assert _is_caught_up_source({"status": "caught_up", "stopped_early": False})
        assert _is_caught_up_source({"status": "healthy", "stopped_early": True})
        assert not _is_caught_up_source({"status": "healthy", "stopped_early": False})

    def test_it_reads_a_stat_row_too(self):
        row = SimpleNamespace(status="caught_up", stopped_early=False)
        assert _is_caught_up_source(row)


class TestTheQueueSaysWhatIsWrong:
    @staticmethod
    def _article(**overrides):
        fields = {
            "url": "https://vecer.test/",
            "title": "Почетна | Вечер",
            "content": "Почетна Вести Спорт Магазин Контакт",
            "ingestion_method": "scrape",
            "published_at": None,
            "source": SimpleNamespace(url="https://vecer.test"),
        }
        fields.update(overrides)
        return SimpleNamespace(**fields)

    def test_the_specific_reason_survives(self):
        """It computed "low_word_count" and reported the generic
        "content_quality", which is the one fact that would have told
        the operator whether to approve or exclude."""
        reasons = stored_article_quality_reasons(self._article())

        assert "content_quality" not in reasons, reasons
        assert "low_word_count" in reasons, reasons

    def test_length_is_not_reported_twice(self):
        """The explicit length test and the quality check's own first
        test use the same threshold."""
        reasons = stored_article_quality_reasons(self._article())

        assert not ("low_word_count" in reasons and "short_content" in reasons), reasons

    def test_a_real_article_is_not_flagged(self):
        body = (
            "Sobranie debated the budget amendment on Thursday, with the "
            "opposition asking for a separate vote on the energy line. The "
            "session ran past midnight and the vote was postponed until next "
            "week. Committee chairs said three ministries had submitted "
            "revised figures after the deadline, which the finance department "
            "disputed in writing."
        )
        reasons = stored_article_quality_reasons(self._article(
            url="https://vecer.test/vesti/2026/budget-session-vote",
            title="Vecer reports on the energy line vote",
            content=body,
            published_at=datetime.datetime(2026, 10, 30, 9, 0, 0),
        ))

        assert reasons == [], reasons


class TestTheEntityQueueSeesPortalChrome:
    """The extractor reads a Macedonian portal's furniture off every
    page. "Прочитај повеќе" had 180 mentions and the review queue had
    no reason to flag it, so it kept accumulating and turned up as a
    connected organisation in client dossiers."""

    @pytest.mark.parametrize("name,entity_type,reason", [
        ("Прочитај повеќе", "organization", "reader_ui_chrome"),
        ("Сподели", "organization", "reader_ui_chrome"),
        ("Погледни галерија", "organization", "reader_ui_chrome"),
        ("Ministry Of", "organization", "truncated_phrase"),
        ("The", "organization", "stopword"),
    ])
    def test_the_chrome_is_flagged(self, name, entity_type, reason):
        assert reason in EntityExtractor.entity_quality_reasons(name, entity_type)

    @pytest.mark.parametrize("name,entity_type", [
        # The gallery is a real institution; the "view gallery" link is not.
        ("Национална галерија", "organization"),
        ("Hristijan Mickoski", "person"),
        ("Venko Filipce", "person"),
        ("Makpetrol", "organization"),
        ("Министерство за финансии", "organization"),
        ("The Guardian", "organization"),
        ("Скопје", "location"),
    ])
    def test_real_names_survive(self, name, entity_type):
        assert EntityExtractor.entity_quality_reasons(name, entity_type) == []


def test_the_audit_script_does_not_keep_its_own_copy_of_the_rules():
    """It held a second transcription of the quality rules, so the
    command an operator runs and the queue they read could disagree
    about what to call a problem -- and did, once one was fixed."""
    import inspect

    import scripts.audit_article_quality as audit

    source = inspect.getsource(audit.quality_reasons)
    assert "stored_article_quality_reasons" in source
    assert "_content_quality_error" not in source


# ------------------------------------------------------- live console


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'ops.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def console(client):
    """A run with one healthy source, one caught up, one degraded, and
    one the operator switched off weeks ago."""
    session = main.SessionFactory()
    # Anchored to the clock, not to the day this was written. Pinned
    # to a literal date, every window below is measured from "now"
    # and the fixture simply ages out of it -- these passed when
    # written and failed nine days later, for no reason in the code.
    now = utc_now()
    try:
        session.add(User(
            email="ops.user@example.com", name="Operations",
            password_hash=main._hash_password(PASSWORD), role=UserRole.ADMIN,
        ))
        sources = {}
        for name, active in (
            ("Telma", True), ("Sitel", True), ("Vecer", True), ("Dnevnik", False),
        ):
            source = Source(
                name=name, url=f"https://{name.lower()}-ops.test",
                country_code="mk", language="mk", source_type="news",
                reliability_score=0.7, is_active=active,
            )
            session.add(source)
            session.flush()
            sources[name] = source

        subject = Entity(
            name="Ilir Besnik", canonical_name="ilir besnik",
            entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
            search_text=search_blob("Ilir Besnik"),
        )
        session.add(subject)
        session.flush()

        run = IngestionRun(
            country_code="mk", run_type="ingest", status="completed",
            started_at=now - datetime.timedelta(minutes=20),
            finished_at=now - datetime.timedelta(minutes=16),
            total_sources=4, total_raw=60, total_new=4,
            total_duplicate=50, total_duplicate_fuzzy=4, total_error=3,
        )
        session.add(run)
        session.flush()
        stats = [
            ("Telma", dict(status="healthy", raw_count=20, new_count=4,
                           duplicate_count=16, error_count=0, stopped_early=False)),
            # Stored as caught up, without the flag the other counter read.
            ("Sitel", dict(status="caught_up", raw_count=20, new_count=0,
                           duplicate_count=20, error_count=0, stopped_early=False)),
            ("Vecer", dict(status="degraded", raw_count=20, new_count=0,
                           duplicate_count=14, error_count=0, stopped_early=False)),
            ("Dnevnik", dict(status="error", raw_count=0, new_count=0,
                             duplicate_count=0, error_count=3, stopped_early=False)),
        ]
        for name, values in stats:
            session.add(IngestionSourceStat(
                run_id=run.id, source_name=name,
                source_url=f"https://{name.lower()}-ops.test",
                source_type="news", rss_enabled=True, scraper_enabled=False,
                discovered_urls=values["raw_count"],
                checked_count=values["raw_count"],
                failed_count=values["error_count"],
                success_count=values["raw_count"] - values["error_count"],
                average_word_count=300.0,
                checked_at=now - datetime.timedelta(minutes=18),
                **values,
            ))

        # One portal's homepage captured several times.
        for index in range(5):
            session.add(Article(
                source_id=sources["Vecer"].id,
                url=f"https://vecer-ops.test/?page={index}",
                title="Почетна | Вечер",
                content="Почетна Вести Спорт Магазин Контакт",
                search_text=search_blob("Почетна Вечер"),
                published_at=now - datetime.timedelta(hours=index + 1),
                content_hash=f"ops-home-{index}", language="mk",
                ingestion_method="scrape", word_count=5,
            ))

        figure = Client(
            name="Besnik Defense Desk", email="figure@example.com",
            client_type=ClientType.POLITICAL_FIGURE, plan=SubscriptionPlan.PRO,
            country_code="mk", language="mk",
        )
        session.add(figure)
        session.flush()
        watch = ClientWatchlistItem(
            client_id=figure.id, item_type=WatchlistItemType.ENTITY,
            label="Ilir Besnik", value="Ilir Besnik", entity_id=subject.id,
            response_assist_enabled=True, priority=1,
        )
        session.add(watch)
        session.flush()

        body = (
            "The council discussed the quarterly report and adjourned before "
            "the final item. Two deputies asked for the minutes to be "
            "circulated in advance next time, which the chair accepted."
        )
        for index in range(3):
            article = Article(
                source_id=sources["Telma"].id,
                url=f"https://telma-ops.test/a{index}",
                title=f"Council report {index}",
                content=body,
                search_text=search_blob(f"Council report {index}", body),
                published_at=now - datetime.timedelta(hours=index + 2),
                content_hash=f"ops-art-{index}", language="mk",
                ingestion_method="rss",
            )
            session.add(article)
            session.flush()
            session.add(EntityMention(
                article_id=article.id, entity_id=subject.id, mention_count=2,
            ))
            # Filed in the schema's default state, which the queue
            # had no word for.
            session.add(AttackReview(
                client_id=figure.id,
                watchlist_item_id=watch.id,
                article_id=article.id,
                status="pending",
                original_detail={
                    "is_attack": True,
                    "attacker": "Arben Zeka",
                    "target": "Ilir Besnik",
                    "allegation": "Arben Zeka accused Ilir Besnik of stalling the report.",
                    "categories": ["competence"],
                    "confidence": 0.6,
                },
            ))
        session.commit()
        return {"client_id": figure.id}
    finally:
        session.close()


@pytest.fixture(scope="module")
def headers(client, console):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "ops.user@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


class TestTheReviewQueueCountsItsOwnRows:
    def test_pending_rows_are_reported_as_needing_a_decision(
        self, client, console, headers
    ):
        payload = client.get(
            "/api/v1/admin/attacks/review?country_code=mk&days=30&status=all&limit=50",
            headers=headers,
        ).json()

        listed = [
            row for row in payload["candidates"]
            if row["review_status"] == "unreviewed"
        ]
        assert payload["summary"]["unreviewed"] == len(listed)
        assert payload["summary"]["unreviewed"] == 3, payload["summary"]

    def test_filtering_for_work_to_do_finds_it(self, client, console, headers):
        """The filter accepts "unreviewed" and the rows said
        "pending", so an operator asking for their work got nothing."""
        payload = client.get(
            "/api/v1/admin/attacks/review?country_code=mk&days=30"
            "&status=unreviewed&limit=50",
            headers=headers,
        ).json()

        assert len(payload["candidates"]) == 3, payload["summary"]

    def test_a_card_shows_the_detection_that_was_filed(
        self, client, console, headers
    ):
        """Re-reading the article finds no attack, so the live
        reading left a card saying "Unknown attacker" with Confirm and
        Not-an-attack underneath: a decision about nothing."""
        payload = client.get(
            "/api/v1/admin/attacks/review?country_code=mk&days=30&status=all&limit=50",
            headers=headers,
        ).json()

        row = payload["candidates"][0]
        assert row["attacker"] == "Arben Zeka", row
        assert row["allegation"], row


class TestTheOverviewAgreesWithItself:
    def test_caught_up_is_one_number(self, client, console, headers):
        live = client.get(
            "/api/v1/admin/live-ops?country_code=mk", headers=headers,
        ).json()
        health = client.get(
            "/api/v1/admin/ingestion/source-health?country_code=mk", headers=headers,
        ).json()

        assert (
            live["ingestion"]["caught_up_sources"]
            == health["summary"]["caught_up_count"]
            == 1
        ), (live["ingestion"], health["summary"])

    def test_needs_attention_is_one_number(self, client, console, headers):
        live = client.get(
            "/api/v1/admin/live-ops?country_code=mk", headers=headers,
        ).json()
        health = client.get(
            "/api/v1/admin/ingestion/source-health?country_code=mk", headers=headers,
        ).json()

        assert (
            live["ingestion"]["attention_sources"]
            == health["summary"]["attention_count"]
        ), (live["ingestion"], health["summary"])


class TestASourceNobodyIsCrawling:
    def test_it_is_not_the_operators_top_priority(self, client, console, headers):
        """Its last crawl failed because it is switched off."""
        queue = client.get(
            "/api/v1/admin/ops/fix-queue?country_code=mk&limit=100", headers=headers,
        ).json()

        health_items = [
            item for item in queue["items"] if item["area"] == "source_health"
        ]
        assert all(item["source_name"] != "Dnevnik" for item in health_items), health_items

    def test_it_is_not_counted_as_needing_attention(self, client, console, headers):
        """The overview reads this count. A source nobody crawls is
        not a source in trouble, and its name in the operator notes
        sends them to debug a decision they made themselves."""
        health = client.get(
            "/api/v1/admin/ingestion/source-health?country_code=mk", headers=headers,
        ).json()

        assert health["summary"]["attention_count"] == 1, health["summary"]
        notes = " ".join(health["summary"]["recommendations"])
        assert "Dnevnik" not in notes, notes

    def test_the_health_view_says_it_is_switched_off(self, client, console, headers):
        health = client.get(
            "/api/v1/admin/ingestion/source-health?country_code=mk", headers=headers,
        ).json()

        by_name = {row["source_name"]: row for row in health["sources"]}
        assert by_name["Dnevnik"]["is_active"] is False
        assert by_name["Telma"]["is_active"] is True
        assert health["summary"]["disabled_count"] == 1

    def test_a_working_source_still_reaches_the_queue(self, client, console, headers):
        """Reverted to ignoring is_active entirely, nothing would be
        flagged at all."""
        queue = client.get(
            "/api/v1/admin/ops/fix-queue?country_code=mk&limit=100", headers=headers,
        ).json()

        health_items = [
            item for item in queue["items"] if item["area"] == "source_health"
        ]
        assert any(item["source_name"] == "Vecer" for item in health_items), health_items


class TestTheQueueBadgeIsTheBacklog:
    def test_it_does_not_shrink_to_the_page_size(self, client, console, headers):
        """Counted off the truncated list, it read the page size, so
        an operator clearing the queue watched it stay still."""
        small = client.get(
            "/api/v1/admin/ops/fix-queue?country_code=mk&limit=3", headers=headers,
        ).json()
        large = client.get(
            "/api/v1/admin/ops/fix-queue?country_code=mk&limit=100", headers=headers,
        ).json()

        assert small["summary"]["total"] == large["summary"]["total"]
        assert small["summary"]["total"] > 3, small["summary"]
        assert len(small["items"]) == 3
        assert small["summary"]["shown"] == 3

    def test_a_repeated_capture_says_so(self, client, console, headers):
        """Seven captures of one homepage arrived as seven identical
        rows, and the operator's real move is the scraper selector."""
        queue = client.get(
            "/api/v1/admin/ops/fix-queue?country_code=mk&limit=100", headers=headers,
        ).json()

        rows = [
            item for item in queue["items"]
            if item["area"] == "article_quality" and "Почетна" in item["title"]
        ]
        assert rows, queue["summary"]
        assert "stored 5 times" in rows[0]["detail"], rows[0]["detail"]
        assert "selector" in rows[0]["detail"]


def _source(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def test_the_entities_tile_is_not_the_entity_search():
    """It was bound to the entity search list -- filtered by whatever
    was in the search box, capped at sixty rows -- so a platform
    total changed when an operator typed."""
    source = _source("frontend/src/App.tsx")
    start = source.index('<Metric label="Articles"')
    block = source[start:start + 1400]
    assert 'value={entityData.length}' not in block, block[:500]
    assert "searchQualityData?.entity_count" in block
