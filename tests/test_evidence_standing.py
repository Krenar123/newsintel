"""Which of the evidence actually stands up, and who is told.

This product's whole claim is that it can tell corroboration from a
burst: several outlets publishing inside the independence window are
one report reaching several desks, not several newsrooms confirming
it. It had three answers to that question and showed the wrong one.

The citation pack marked a burst as "same moment". The party
briefing's evidence buckets did the same, deciding by timing. The
claim support matrix counted distinct sources, called four outlets
inside twenty minutes "source supported", put a green pill on it and
wrote "may be used as a sourced coverage point" underneath -- to a
party about to stand at a podium. That is the exact mistake the
independence gap exists to prevent, offered as the product's
strongest word.

The two buckets that got it right were rendered nowhere: not in the
war room, not in the clipboard copy, not in the PDF. And they could
not have worked anyway, because they grouped articles by the first
twelve words of the headline, which only ever matches a syndicated
copy -- two newsrooms write two headlines, so every real burst
arrived as a pile of single-source items.
"""

import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.clock import utc_now
from src.api import main
from src.intelligence.drafting import party_briefing_strategy
from src.intelligence.grounding import (
    build_claim_support_matrix,
    claim_matrix_verification_notes,
)
from src.intelligence.verification import (
    INDEPENDENT_GAP_MINUTES,
    independently_carried,
)
from src.search.normalization import search_blob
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
    User,
    UserRole,
    WatchlistItemType,
)

PASSWORD = "Str0ng-Passw0rd!"

# On the clock, not on the day this was written: the briefing
# below asks for a thirty-day window measured from now, and a
# pinned fixture just ages out of it.
BASE = utc_now()


def _article(source_id, minutes):
    return SimpleNamespace(
        source_id=source_id,
        published_at=BASE + datetime.timedelta(minutes=minutes),
        fetched_at=None,
        ingested_at=None,
    )


class TestTheOneTimingTest:
    def test_a_burst_is_not_corroboration(self):
        burst = [_article(1, 0), _article(2, 7), _article(3, 14), _article(4, 21)]
        assert not independently_carried(burst)

    def test_a_later_newsroom_is(self):
        spread = [_article(1, 0), _article(2, INDEPENDENT_GAP_MINUTES + 30)]
        assert independently_carried(spread)

    def test_one_outlet_twice_is_still_one_outlet(self):
        """Waiting two hours and running a second piece is not a
        second newsroom checking the facts."""
        same = [_article(1, 0), _article(1, INDEPENDENT_GAP_MINUTES + 30)]
        assert not independently_carried(same)

    def test_undated_articles_cannot_confirm_anything(self):
        undated = [
            SimpleNamespace(source_id=1, published_at=None, fetched_at=None,
                            ingested_at=None),
            SimpleNamespace(source_id=2, published_at=None, fetched_at=None,
                            ingested_at=None),
        ]
        assert not independently_carried(undated)


class TestTheClaimMatrixAppliesIt:
    @staticmethod
    def _articles(placements):
        rows = []
        for index, (source_id, minutes) in enumerate(placements):
            body = (
                "The energy tender was awarded to a single bidder after the "
                "second round, according to a statement circulated to "
                "newsrooms. The ministry has not answered questions. "
            )
            rows.append(SimpleNamespace(
                id=index + 1,
                source_id=source_id,
                source=SimpleNamespace(
                    id=source_id, name=f"Outlet {source_id}",
                    source_type="news", reliability_score=0.8,
                ),
                url=f"https://news.test/claim/{index + 1}",
                summaries=[],
                title="Energy tender awarded to a single bidder",
                content=body,
                search_text=search_blob("energy tender single bidder", body),
                published_at=BASE + datetime.timedelta(minutes=minutes),
                fetched_at=None,
                ingested_at=None,
            ))
        return rows

    def _matrix(self, placements):
        return build_claim_support_matrix(
            topic="single bidder",
            requirements=None,
            articles=self._articles(placements),
            legal_context=[],
        )

    def test_four_outlets_in_one_moment_are_not_source_supported(self):
        """It had a green pill and "may be used as a sourced coverage
        point" under it."""
        rows = self._matrix([(1, 0), (2, 7), (3, 14), (4, 21)])

        assert rows, rows
        assert rows[0]["status"] == "same_moment", rows[0]
        assert "one story" in rows[0]["safe_use"].lower(), rows[0]["safe_use"]

    def test_two_outlets_hours_apart_still_are(self):
        """The easy way to break the fix above is to stop calling
        anything corroborated."""
        rows = self._matrix([(1, 0), (2, INDEPENDENT_GAP_MINUTES + 60)])

        assert rows[0]["status"] == "source_supported", rows[0]

    def test_one_outlet_is_still_single_source(self):
        rows = self._matrix([(1, 0)])

        assert rows[0]["status"] == "single_source", rows[0]

    def test_the_verification_notes_say_why(self):
        rows = self._matrix([(1, 0), (2, 7), (3, 14)])
        notes = claim_matrix_verification_notes(rows)

        assert any("one story, not confirmation" in note for note in notes), notes

    def test_a_burst_claim_is_not_a_talking_point(self):
        """Scored only on "single_source" it landed on neither the
        supported list nor the avoid list, and simply vanished."""
        rows = self._matrix([(1, 0), (2, 7), (3, 14)])
        strategy = party_briefing_strategy(
            topic="single bidder",
            objective=None,
            audience=None,
            tone=None,
            evidence_brief=[],
            citation_pack=[],
            claim_support_matrix=rows,
            claims_to_verify=[],
            do_not_say=[],
            risk_warnings=[],
            legal_context=[],
            grounding_contract={"decision": "caution"},
            attack_categories={},
            source_count=3,
            article_count=3,
        )

        assert "single bidder" not in (strategy.get("supported_claims") or [])
        assert "single bidder" in (strategy.get("claims_to_avoid") or [])


# ------------------------------------------------------------- live war room


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'standing.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def war_room(client):
    """Three clustered stories: a burst, a genuine follow-up hours
    later, and one portal alone. Real outlets write their own
    headlines, so none of these share a title."""
    session = main.SessionFactory()
    try:
        session.add(User(
            email="ops.standing@example.com", name="Operations",
            password_hash=main._hash_password(PASSWORD), role=UserRole.ADMIN,
        ))
        sources = {}
        for name, score in (
            ("Telma", 0.85), ("Sitel", 0.80), ("Kanal5", 0.78),
            ("Alsat", 0.75), ("Portal A", 0.30),
        ):
            source = Source(
                name=name, url=f"https://{name.lower().replace(' ', '')}-wr.test",
                country_code="mk", language="mk", source_type="news",
                reliability_score=score,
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

        party = Client(
            name="Party War Room", email="party.standing@example.com",
            client_type=ClientType.POLITICAL_PARTY,
            plan=SubscriptionPlan.ENTERPRISE, country_code="mk", language="mk",
            identity_verified_at=datetime.datetime(2026, 11, 1),
        )
        session.add(party)
        session.flush()
        session.add(ClientWatchlistItem(
            client_id=party.id, item_type=WatchlistItemType.TOPIC,
            label="energy tender", value="energy tender",
            response_assist_enabled=True, priority=1,
        ))

        counter = [0]

        def story(title, status, rows):
            records = []
            for outlet, headline, body, minutes in rows:
                counter[0] += 1
                when = BASE - datetime.timedelta(minutes=minutes)
                article = Article(
                    source_id=sources[outlet].id,
                    url=f"https://news.test/wr/{counter[0]}",
                    title=headline, content=body,
                    search_text=search_blob(headline, body),
                    published_at=when, fetched_at=when, ingested_at=when,
                    content_hash=f"wr-{counter[0]}", language="mk",
                    ingestion_method="rss", is_processed=True,
                )
                session.add(article)
                session.flush()
                session.add(EntityMention(
                    article_id=article.id, entity_id=subject.id, mention_count=2,
                ))
                records.append(article)
            cluster = StoryCluster(
                country_code="mk", title=title,
                canonical_key=title.lower().replace(" ", "-"), status=status,
                article_count=len(records),
                source_count=len({row.source_id for row in records}),
                average_reliability=0.7,
                first_published_at=min(row.published_at for row in records),
                last_published_at=max(row.published_at for row in records),
                summary=f"{title}.",
            )
            session.add(cluster)
            session.flush()
            for row in records:
                session.add(StoryClusterArticle(
                    cluster_id=cluster.id, article_id=row.id,
                    source_id=row.source_id,
                ))

        burst_body = (
            "The energy tender was awarded to a single bidder after the second "
            "round, according to a statement circulated to newsrooms this "
            "morning. The ministry has not answered questions about scoring. "
        )
        later_body = (
            "Two committee members told reporters the energy tender scoring "
            "sheet was revised after bids closed, a claim the ministry "
            "rejects. The energy tender file has been requested. "
        )
        alone_body = (
            "A memo seen by the portal suggests the energy tender shortlist was "
            "agreed before the call closed. No other outlet has it. "
        )
        story("Energy tender single bidder", "multi_source", [
            ("Telma", "Energy tender awarded to single bidder", burst_body, 600),
            ("Sitel", "One bidder left standing in energy tender", burst_body, 593),
            ("Kanal5", "Ministry confirms sole bid on energy contract", burst_body, 586),
            ("Alsat", "Energy contract goes to the only bidder", burst_body, 579),
        ])
        story("Energy tender scoring revised", "validated", [
            ("Telma", "Committee says energy tender scoring was revised", later_body, 540),
            ("Sitel", "Second member confirms energy tender scoring change", later_body, 240),
        ])
        story("Energy tender shortlist memo", "single_source", [
            ("Portal A", "Memo suggests energy tender shortlist pre-agreed", alone_body, 480),
        ])
        session.commit()
        return party.id
    finally:
        session.close()


@pytest.fixture(scope="module")
def headers(client, war_room):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "ops.standing@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.fixture(scope="module")
def briefing(client, war_room, headers):
    response = client.post(
        f"/api/v1/clients/{war_room}/party-briefing",
        json={
            "topic": "energy tender", "objective": "explain the scoring",
            "audience": "press", "tone": "calm", "days": 30,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


class TestTheBucketsSplitRealCoverage:
    def test_the_burst_is_its_own_group(self, briefing):
        """Grouped on the first twelve words of the headline, which
        two newsrooms never share, every burst arrived as a pile of
        single-source items and this bucket was always empty."""
        one_story = briefing["one_story_claims"]

        assert len(one_story) == 4, one_story
        outlets = {item["source_name"] for item in one_story}
        assert outlets == {"Telma", "Sitel", "Kanal5", "Alsat"}, outlets

    def test_the_follow_up_is_corroborated(self, briefing):
        verified = briefing["verified_facts"]

        assert len(verified) == 2, verified
        assert {item["source_name"] for item in verified} == {"Telma", "Sitel"}

    def test_the_lone_portal_stands_alone(self, briefing):
        single = briefing["single_source_claims"]

        assert len(single) == 1, single
        assert single[0]["source_name"] == "Portal A"


class TestTheDocumentThatLeavesTheBuilding:
    def test_the_pdf_says_what_stands_up(self, client, war_room, headers, briefing):
        """The party takes this to a podium, and it printed the
        evidence as one flat list."""
        from src.delivery.briefing_export import BriefingExportGenerator

        session = main.SessionFactory()
        try:
            record = session.get(Client, war_room)
            builder = BriefingExportGenerator(Path(settings.reports_dir))
            elements = builder._evidence_standing_section(briefing)
        finally:
            session.close()

        text = " ".join(
            getattr(element, "text", "") for element in elements
        )
        assert "What Stands Up" in text
        assert "Independently carried" in text
        assert "One story, several desks" in text
        assert "One outlet only" in text
        assert "not confirmation" in text

    def test_the_party_pdf_includes_that_section(self):
        """Built and never added to the document is the same as not
        built at all."""
        import inspect

        from src.delivery.briefing_export import BriefingExportGenerator

        source = inspect.getsource(BriefingExportGenerator.generate_party_briefing)
        assert "_evidence_standing_section" in source, source


def _source(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class TestWhatTheWarRoomRenders:
    def test_the_three_groups_are_on_the_screen(self):
        """Computed all along, typed in the frontend, and rendered in
        no panel, no clipboard copy and no PDF."""
        panels = _source("frontend/src/briefingPanels.tsx")
        assert "EvidenceStandingPanel" in panels
        for field in ("verified_facts", "one_story_claims", "single_source_claims"):
            assert field in panels, field

        app = _source("frontend/src/App.tsx")
        assert "<EvidenceStandingPanel briefing={partyBriefing} />" in app
        assert "evidenceStandingLines(partyBriefing)" in app

    def test_a_burst_does_not_get_the_green_pill(self):
        """Both places that draw this spelled the rule out inline and
        neither knew about bursts."""
        ui = _source("frontend/src/ui.tsx")
        start = ui.index("export function claimStatusTone")
        body = ui[start:start + 400]
        assert '"same_moment"' in body, body
        assert body.index('"green"') < body.index('"same_moment"'), body

        for path in ("frontend/src/App.tsx", "frontend/src/briefingPanels.tsx"):
            source = _source(path)
            assert 'item.status === "source_supported" ? "green"' not in source, path
            assert "claimStatusTone(" in source, path

    def test_the_war_room_can_reach_its_own_client_list(self):
        """Fetched only on the Clients page, the Party Briefing form
        answered every submit with "Select or create a client first"
        until the operator visited Clients and came back."""
        app = _source("frontend/src/App.tsx")
        start = app.index('queryKey: ["clients"]')
        block = app[start:start + 240]
        assert 'view === "demo"' in block, block
