"""Walking the four workspaces nobody had opened as a client.

An agency, an analyst, a due-diligence desk and a reader abroad. The
same root cause turned up in all of them that the figure, the party
and the newsroom had already shown: severity, advice and vocabulary
were written for one persona and reused for the rest.

The agency's morning was ranked by volume, so six outlets carrying a
bank's branch-opening announcement outranked an anti-corruption body
accusing another of its accounts over a tender -- both scored
"critical", and the louder one won the tie. The account whose story
was dying down, which is the one an agency most wants to stop
briefing on, had been dropped before the desk saw it. The "Evidence
to attach" list under a line naming one client was built from every
account at once, so a bank's update came with somebody else's
corruption coverage attached.

The due-diligence desk screening a counterparty was told to preserve
evidence and escalate for legal review about that counterparty's
reputation, directly beside its own warning not to treat media
allegations as proven.

And a reader in Melbourne, whose digest exists so they do not have to
read every portal, was shown the same bus-fare story four times out
of six -- each copy announcing "4 outlets have reported this".
"""

import datetime
import re

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.clock import utc_now
from src.api import main
from src.api.main import (
    _client_brief_actions,
    _client_chat_mode,
    _recommended_action,
    _risk_severity,
)
from src.intelligence.digest import build_reader_digest
from src.intelligence.triage import _update_text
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

DEFENCE_PHRASES = ("response pack", "legal review", "rebuttal", "preserve evidence")


# ---------------------------------------------------------------- units


class TestLoudIsNotTheSameAsBad:
    """Severity is how much trouble an item is in, and trouble needs a
    sign of trouble. Spread alone could reach the top band, which put
    a branch-opening announcement above a corruption accusation."""

    def test_wide_neutral_coverage_is_not_critical(self):
        severity = _risk_severity(
            article_count=6,
            source_count=6,
            negative_count=0,
            attack_count=0,
            priority=2,
            item_type=WatchlistItemType.ENTITY.value,
        )
        assert severity == "medium", severity

    def test_an_accusation_still_is(self):
        severity = _risk_severity(
            article_count=4,
            source_count=4,
            negative_count=0,
            attack_count=4,
            priority=1,
            item_type=WatchlistItemType.ENTITY.value,
        )
        assert severity == "critical", severity

    def test_one_negative_signal_lifts_the_ceiling(self):
        """The ceiling is about absence of signal, not about volume.
        Reverted to a blanket cap it would quieten real trouble."""
        severity = _risk_severity(
            article_count=12,
            source_count=8,
            negative_count=6,
            attack_count=0,
            priority=1,
            item_type=WatchlistItemType.ENTITY.value,
        )
        assert severity == "critical", severity

    def test_spread_saturates(self):
        """Past a handful of outlets, more outlets say nothing more.
        Uncapped, spread was the largest single term in the score."""
        four = _risk_severity(
            article_count=1, source_count=4, negative_count=1,
            attack_count=0, priority=4, item_type=WatchlistItemType.ENTITY.value,
        )
        twenty = _risk_severity(
            article_count=1, source_count=20, negative_count=1,
            attack_count=0, priority=4, item_type=WatchlistItemType.ENTITY.value,
        )
        assert four == twenty, (four, twenty)


class TestTheAdviceKnowsWhoIsReading:
    def test_a_due_diligence_desk_is_not_defending_the_company(self):
        action = _recommended_action(
            "critical", 4,
            item_type=WatchlistItemType.ENTITY.value,
            client_type=ClientType.BUSINESS_RISK.value,
        )
        for phrase in DEFENCE_PHRASES:
            assert phrase not in action.lower(), action
        assert "file" in action.lower(), action

    def test_a_defence_client_still_gets_the_defence_line(self):
        """The easy way to break the fix above is to quiet everyone."""
        action = _recommended_action(
            "critical", 4,
            item_type=WatchlistItemType.ENTITY.value,
            client_type=ClientType.POLITICAL_FIGURE.value,
        )
        assert "response pack" in action.lower(), action


class TestTheQuestionsTheWorkspaceItselfOffers:
    """Each of these is a one-click button in some persona's own
    prompt list, and each matched none of its own trigger terms."""

    def test_a_hyphen_does_not_defeat_the_single_source_question(self):
        assert _client_chat_mode(
            "Which stories are single-source risks?", "auto"
        ) == "verification"

    def test_who_is_mentioning_is_a_question_about_sources(self):
        assert _client_chat_mode(
            "Who is mentioning our client the most?", "auto"
        ) == "sources"

    def test_which_client_needs_attention_is_about_accounts(self):
        assert _client_chat_mode(
            "Which client issue needs attention today?", "auto"
        ) == "accounts"

    def test_what_changed_is_a_comparison(self):
        assert _client_chat_mode(
            "What changed since the last period?", "auto"
        ) == "change"


class TestAnAgencyUpdateIsPastedIntoClientEmail:
    def test_quiet_accounts_are_not_told_to_open_a_response_pack(self):
        text = _update_text(
            label="Skopje Brewery",
            risk_item={
                "article_count": 3, "source_count": 3,
                "attack_count": 0, "severity": "medium",
            },
            movement_note="3, against 3 before.",
            days=7,
            latest_headline="Skopje Brewery changes bottle supplier",
            latest_source="Telma",
        )
        assert "response pack" not in text.lower(), text
        assert "monitoring note" in text.lower(), text

    def test_an_account_under_attack_still_is(self):
        text = _update_text(
            label="Makpetrol",
            risk_item={
                "article_count": 4, "source_count": 4,
                "attack_count": 4, "severity": "critical",
                "attack_categories": {"corruption": 4},
            },
            movement_note="4 new, nothing in the window before.",
            days=7,
            latest_headline="Commission accuses Makpetrol over tender",
            latest_source="Telma",
        )
        assert "response pack" in text.lower(), text

    def test_counts_of_one_are_singular(self):
        text = _update_text(
            label="Alkaloid",
            risk_item={
                "article_count": 1, "source_count": 1,
                "attack_count": 0, "severity": "low",
            },
            movement_note="1, down from 6.",
            days=30,
            latest_headline="Alkaloid renews export licence",
            latest_source="Nova Makedonija",
        )
        assert "1 item over" in text, text
        assert "1 outlet." in text, text


# ------------------------------------------------------------- the reader


class _FakeSource:
    def __init__(self, name):
        self.name = name


class _FakeArticle:
    def __init__(self, article_id, title, source_name):
        self.id = article_id
        self.title = title
        self.source = _FakeSource(source_name)
        self.source_id = source_name
        self.url = f"https://news.test/{article_id}"
        self.published_at = utc_now()
        self.fetched_at = None
        self.ingested_at = None
        self.entity_mentions = []


class TestOneStoryIsOneEntry:
    """A digest whose promise is that the reader does not have to open
    every portal filled four of its six slots with one bus-fare rise."""

    @staticmethod
    def _digest():
        articles = [
            _FakeArticle(1, "Skopje bus fares rise", "Telma"),
            _FakeArticle(2, "Skopje bus fares rise", "Sitel"),
            _FakeArticle(3, "Skopje bus fares rise", "Kanal5"),
            _FakeArticle(4, "Skopje bus fares rise", "Alsat"),
            _FakeArticle(5, "Skopje water works begin", "Nova Makedonija"),
            _FakeArticle(6, "Skopje parking zones redrawn", "Portal A"),
            _FakeArticle(7, "Skopje market roof repaired", "Sloboden Pecat"),
            _FakeArticle(8, "Skopje bridge lighting switched on", "Kanal 5 Plus"),
            _FakeArticle(9, "Skopje school term dates set", "Vecer"),
            _FakeArticle(10, "Skopje tram study published", "Fokus"),
            _FakeArticle(11, "Skopje library reopens", "Koha"),
        ]
        reach = {
            1: {"cluster_id": 10, "source_count": 4, "status": "validated"},
            2: {"cluster_id": 10, "source_count": 4, "status": "validated"},
            3: {"cluster_id": 10, "source_count": 4, "status": "validated"},
            4: {"cluster_id": 10, "source_count": 4, "status": "validated"},
            5: {"cluster_id": 11, "source_count": 1, "status": "single_source"},
        }
        item = ClientWatchlistItem(
            item_type=WatchlistItemType.TOPIC, label="Skopje", value="Skopje",
        )
        return build_reader_digest(
            client=Client(name="Reader", client_type=ClientType.DIASPORA),
            articles=articles,
            watchlist=[item],
            reach=reach,
            days=1,
        )

    def test_the_same_story_is_shown_once(self):
        digest = self._digest()
        titles = [story["what_happened"] for story in digest["stories"]]
        assert titles.count("Skopje bus fares rise") == 1, titles
        assert len(titles) == len(set(titles)), titles

    def test_the_other_outlets_are_named_rather_than_repeated(self):
        digest = self._digest()
        bus = next(
            story for story in digest["stories"]
            if story["what_happened"] == "Skopje bus fares rise"
        )
        assert sorted(bus["also_reported_by"]) == ["Alsat", "Kanal5", "Sitel"]

    def test_the_outlet_count_matches_the_stories_shown(self):
        """Counting outlets over every matched article while counting
        stories after the cap produced "6 stories, from 6 outlets"
        out of three stories and four papers."""
        digest = self._digest()
        shown = {story["source_name"] for story in digest["stories"]}
        shown |= {
            name for story in digest["stories"]
            for name in story["also_reported_by"]
        }
        assert f"from {len(shown)} outlets" in digest["summary"], digest["summary"]


class TestAReaderIsNotAnOperator:
    def test_the_brief_actions_hold_no_rebuttal(self):
        actions = _client_brief_actions(
            Client(name="Reader", client_type=ClientType.DIASPORA),
            articles=[],
            risk_items=[{
                "label": "Skopje",
                "recommended_action": "Read more than one outlet.",
                "attack_count": 3,
            }],
        )
        joined = " ".join(actions).lower()
        for phrase in DEFENCE_PHRASES:
            assert phrase not in joined, actions
        assert "external use" not in joined, actions

    def test_a_screening_desk_has_no_rebuttal_to_publish(self):
        """It is looking at a third party, same as a newsroom."""
        actions = _client_brief_actions(
            Client(name="Screener", client_type=ClientType.BUSINESS_RISK),
            articles=[],
            risk_items=[{
                "label": "Makpetrol",
                "recommended_action": "Record the sources and dates in the file.",
                "attack_count": 4,
            }],
        )
        assert "rebuttal" not in " ".join(actions).lower(), actions

    def test_an_agency_still_gets_the_operator_actions(self):
        actions = _client_brief_actions(
            Client(name="Agency", client_type=ClientType.PR_AGENCY),
            articles=[],
            risk_items=[{
                "label": "Makpetrol",
                "recommended_action": "Prepare response pack now.",
                "attack_count": 3,
            }],
        )
        joined = " ".join(actions).lower()
        assert "response pack" in joined, actions


# -------------------------------------------------------- live workspaces


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'personas.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def workspaces(client):
    """An agency with four accounts moving at different speeds, and a
    due-diligence desk watching one of them as a counterparty."""
    session = main.SessionFactory()
    # Anchored to the clock, not to the day this was written. Pinned
    # to a literal date, every window below is measured from "now"
    # and the fixture simply ages out of it -- these passed when
    # written and failed nine days later, for no reason in the code.
    now = utc_now()
    try:
        sources = {}
        for name, score in (
            ("Telma", 0.85), ("Sitel", 0.80), ("Kanal5", 0.78),
            ("Alsat", 0.75), ("Nova Makedonija", 0.68), ("Sloboden Pecat", 0.70),
        ):
            source = Source(
                name=name,
                url=f"https://{name.lower().replace(' ', '')}-desk.test",
                country_code="mk", language="mk", source_type="news",
                reliability_score=score,
            )
            session.add(source)
            session.flush()
            sources[name] = source

        entities = {}
        for name in (
            "Makpetrol", "Stopanska Banka", "Alkaloid", "Skopje Brewery",
            "Komisija",
        ):
            entity = Entity(
                name=name, canonical_name=name,
                entity_type=EntityType.ORGANIZATION,
                status=EntityStatus.APPROVED, search_text=search_blob(name),
            )
            session.add(entity)
            session.flush()
            entities[name] = entity

        agency = Client(
            name="Vardar Communications", email="agency@example.com",
            client_type=ClientType.PR_AGENCY, plan=SubscriptionPlan.ENTERPRISE,
            country_code="mk", language="mk",
        )
        session.add(agency)
        session.flush()
        session.add(User(
            email="agency.user@example.com", name="Account Director",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT, client_id=agency.id,
        ))
        for priority, name in enumerate(
            ("Makpetrol", "Stopanska Banka", "Alkaloid", "Skopje Brewery"),
            start=1,
        ):
            session.add(ClientWatchlistItem(
                client_id=agency.id, item_type=WatchlistItemType.ENTITY,
                label=name, value=name, entity_id=entities[name].id,
                priority=priority, response_assist_enabled=True,
            ))

        diligence = Client(
            name="Adriatic Due Diligence", email="risk@example.com",
            client_type=ClientType.BUSINESS_RISK, plan=SubscriptionPlan.ENTERPRISE,
            country_code="mk", language="mk",
        )
        session.add(diligence)
        session.flush()
        session.add(User(
            email="risk.user@example.com", name="Screener",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT, client_id=diligence.id,
        ))
        session.add(ClientWatchlistItem(
            client_id=diligence.id, item_type=WatchlistItemType.ENTITY,
            label="Makpetrol", value="Makpetrol",
            entity_id=entities["Makpetrol"].id, priority=1,
            response_assist_enabled=True,
        ))

        counter = [0]

        def story(
            entity_name, title, body, outlets, hours_ago, extra=(),
            sentiment=None,
        ):
            for index, outlet in enumerate(outlets):
                counter[0] += 1
                when = now - datetime.timedelta(hours=hours_ago + index)
                article = Article(
                    source_id=sources[outlet].id,
                    url=f"https://news.test/p/{counter[0]}",
                    title=f"{title} - {outlet}",
                    content=body * 4,
                    search_text=search_blob(title, body),
                    published_at=when,
                    content_hash=f"persona-{counter[0]}",
                    language="mk",
                )
                session.add(article)
                session.flush()
                for mentioned in (entity_name, *extra):
                    session.add(EntityMention(
                        article_id=article.id,
                        entity_id=entities[mentioned].id,
                        mention_count=2,
                        sentiment_score=sentiment,
                    ))

        # Broke this morning, named accuser, corruption language.
        story(
            "Makpetrol",
            "Komisija accused Makpetrol over the fuel tender",
            "The Komisija accused Makpetrol of abuse of office in the fuel "
            "tender awarded last spring. ",
            ["Telma", "Sitel", "Kanal5", "Sloboden Pecat"],
            hours_ago=5,
            extra=("Komisija",),
        )
        # Wider, louder, and entirely neutral.
        story(
            "Stopanska Banka",
            "Stopanska Banka opens new branches",
            "Stopanska Banka announced an expansion of its branch network. ",
            ["Telma", "Sitel", "Kanal5", "Alsat", "Nova Makedonija",
             "Sloboden Pecat"],
            hours_ago=10,
        )
        # Also serious, also "critical", but on far more articles and a
        # lower score. Only ordering by the score keeps it behind
        # Makpetrol; ordering by volume, which is what the band fell
        # back on, puts it in front.
        story(
            "Skopje Brewery",
            "Skopje Brewery changes its bottle supplier",
            "Skopje Brewery confirmed a change of glass supplier. ",
            ["Telma", "Sitel", "Kanal5", "Alsat", "Telma", "Sitel", "Kanal5"],
            hours_ago=12,
        )
        story(
            "Skopje Brewery",
            "Skopje Brewery criticised over the supplier switch",
            "The switch drew criticism from the bottlers' association. ",
            ["Alsat"],
            hours_ago=11,
            sentiment=-0.6,
        )
        # One item now, six in the window before: the account going quiet.
        story(
            "Alkaloid",
            "Alkaloid renews its export licence",
            "Alkaloid said its export licence has been renewed unchanged. ",
            ["Nova Makedonija"],
            hours_ago=20,
        )
        # Enough volume that the coverage tile cannot report the
        # length of its own twenty-row display slice.
        story(
            "Stopanska Banka",
            "Stopanska Banka publishes quarterly results",
            "Stopanska Banka published quarterly results in line with its "
            "own forecast. ",
            ["Telma", "Sitel", "Kanal5", "Alsat", "Nova Makedonija",
             "Sloboden Pecat"],
            hours_ago=30,
        )
        story(
            "Alkaloid",
            "Alkaloid plant inspection concluded",
            "The inspection of the Alkaloid plant concluded without findings. ",
            ["Telma", "Sitel", "Kanal5", "Alsat", "Nova Makedonija",
             "Sloboden Pecat"],
            hours_ago=24 * 9,
        )
        session.commit()
        return {"agency": agency.id, "diligence": diligence.id}
    finally:
        session.close()


def _headers(client, email):
    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.fixture(scope="module")
def agency_headers(client, workspaces):
    return _headers(client, "agency.user@example.com")


@pytest.fixture(scope="module")
def diligence_headers(client, workspaces):
    return _headers(client, "risk.user@example.com")


class TestTheAgencyMorning:
    def test_the_accusation_outranks_the_announcement(
        self, client, workspaces, agency_headers
    ):
        dashboard = client.get(
            f"/api/v1/clients/{workspaces['agency']}/dashboard?days=7&refresh=true",
            headers=agency_headers,
        ).json()
        labels = [row["label"] for row in dashboard["risk_items"]]
        assert labels[0] == "Makpetrol", dashboard["risk_items"]

    def test_the_band_is_decided_by_signal_not_volume(
        self, client, workspaces, agency_headers
    ):
        dashboard = client.get(
            f"/api/v1/clients/{workspaces['agency']}/dashboard?days=7&refresh=true",
            headers=agency_headers,
        ).json()
        by_label = {row["label"]: row for row in dashboard["risk_items"]}
        assert by_label["Makpetrol"]["severity"] == "critical"
        assert by_label["Stopanska Banka"]["severity"] == "medium", by_label
        assert (
            by_label["Makpetrol"]["risk_score"]
            > by_label["Stopanska Banka"]["risk_score"]
        )

    def test_the_account_going_quiet_reaches_the_desk(
        self, client, workspaces, agency_headers
    ):
        """It carries no signal, so the risk list drops it -- which is
        right for a risk list and wrong for the one panel whose job is
        to say which of an agency's accounts moved."""
        triage = client.get(
            f"/api/v1/clients/{workspaces['agency']}/triage?days=7",
            headers=agency_headers,
        ).json()
        by_label = {desk["label"]: desk for desk in triage["desks"]}
        assert "Alkaloid" in by_label, list(by_label)
        assert by_label["Alkaloid"]["movement"] == "fading", by_label["Alkaloid"]
        assert by_label["Alkaloid"]["status"] == "quiet", by_label["Alkaloid"]

    def test_every_account_update_names_its_latest_story(
        self, client, workspaces, agency_headers
    ):
        """Read out of the attack list, the headline was blank for
        every account with nothing hostile said about it."""
        triage = client.get(
            f"/api/v1/clients/{workspaces['agency']}/triage?days=7",
            headers=agency_headers,
        ).json()
        for desk in triage["desks"]:
            assert desk["latest_headline"], desk
            assert "Most recent:" in desk["what_to_send"], desk

    def test_the_desk_follows_a_window_the_page_can_select(
        self, client, workspaces, agency_headers
    ):
        """The page offers ninety days and the endpoint capped at
        thirty, so the control above the panel could not reach it."""
        response = client.get(
            f"/api/v1/clients/{workspaces['agency']}/triage?days=90",
            headers=agency_headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["window_days"] == 90


class TestTheDueDiligenceDesk:
    def test_it_is_not_handed_the_counterparty_defence_script(
        self, client, workspaces, diligence_headers
    ):
        dashboard = client.get(
            f"/api/v1/clients/{workspaces['diligence']}/dashboard?days=7&refresh=true",
            headers=diligence_headers,
        ).json()
        actions = [row["recommended_action"] for row in dashboard["risk_items"]]
        assert actions
        for action in actions:
            for phrase in DEFENCE_PHRASES:
                assert phrase not in action.lower(), action


class TestTheChatReachesWhatTheScreenAlreadyKnows:
    def test_the_agency_is_told_which_account_needs_it(
        self, client, workspaces, agency_headers
    ):
        answer = client.post(
            f"/api/v1/clients/{workspaces['agency']}/chat",
            json={"question": "Which client issue needs attention today?"},
            headers=agency_headers,
        ).json()
        assert answer["mode"] == "accounts", answer["mode"]
        assert "Makpetrol" in answer["answer"], answer["answer"]

    def test_a_single_subject_client_has_no_accounts_to_rank(
        self, client, workspaces, diligence_headers
    ):
        """The mode exists for a book of accounts. Anyone else should
        fall back, not be handed an empty desk."""
        answer = client.post(
            f"/api/v1/clients/{workspaces['diligence']}/chat",
            json={"question": "Which client issue needs attention today?"},
            headers=diligence_headers,
        ).json()
        assert answer["mode"] != "accounts", answer

    def test_what_changed_compares_two_windows(
        self, client, workspaces, agency_headers
    ):
        answer = client.post(
            f"/api/v1/clients/{workspaces['agency']}/chat",
            json={"question": "What changed since the last period?", "days": 7},
            headers=agency_headers,
        ).json()
        assert answer["mode"] == "change", answer["mode"]
        assert "Alkaloid" in answer["answer"], answer["answer"]
        assert "from 6" in answer["answer"], answer["answer"]

    def test_the_single_source_question_is_answered_not_deflected(
        self, client, workspaces, agency_headers
    ):
        """The desk endpoint is for clients who publish their own
        reporting and must stay that way, but the question itself is
        answerable from the spread already on each risk item."""
        answer = client.post(
            f"/api/v1/clients/{workspaces['agency']}/chat",
            json={"question": "Which stories are single-source risks?"},
            headers=agency_headers,
        ).json()
        assert answer["mode"] == "single_source", answer["mode"]
        assert "outlet" in answer["answer"].lower(), answer["answer"]

    def test_the_chat_is_still_not_a_way_into_the_verification_desk(
        self, client, workspaces, agency_headers
    ):
        """Nothing cluster-derived may reach a client the endpoint
        refuses."""
        answer = client.post(
            f"/api/v1/clients/{workspaces['agency']}/chat",
            json={"question": "What needs independent verification?"},
            headers=agency_headers,
        ).json()
        assert answer["mode"] != "verification", answer["mode"]
        refused = client.get(
            f"/api/v1/clients/{workspaces['agency']}/verification?days=7",
            headers=agency_headers,
        )
        assert refused.status_code == 400, refused.text


class TestTheCoverageTileIsNotItsOwnPageSize:
    def test_the_count_is_not_the_display_slice(
        self, client, workspaces, agency_headers
    ):
        """It reported the length of the twenty-row list it shows, so
        it stopped at twenty however much the client was in the news."""
        dashboard = client.get(
            f"/api/v1/clients/{workspaces['agency']}/dashboard?days=30&refresh=true",
            headers=agency_headers,
        ).json()
        assert dashboard["metrics"]["matched_articles"] > len(
            dashboard["recent_articles"]
        ), dashboard["metrics"]
        assert dashboard["metrics"]["matched_articles_capped"] is False


class TestTheCoverageTileSaysWhetherNineIsALot:
    def test_the_dashboard_reports_the_window_before(
        self, client, workspaces, agency_headers
    ):
        """A count on its own leaves the reader to work out whether
        it is a lot; the comparison is the part that means
        something."""
        dashboard = client.get(
            f"/api/v1/clients/{workspaces['agency']}/dashboard?days=7&refresh=true",
            headers=agency_headers,
        ).json()

        assert "previous_matched_articles" in dashboard["metrics"], dashboard["metrics"]
        # The fixture's older Alkaloid coverage sits nine days back,
        # which is inside the seven days before this window.
        assert dashboard["metrics"]["previous_matched_articles"] == 6, (
            dashboard["metrics"]
        )

    def test_the_two_windows_do_not_overlap(
        self, client, workspaces, agency_headers
    ):
        """Counted without an upper bound, "before" would include
        everything in "now" as well and no tile could ever fall."""
        dashboard = client.get(
            f"/api/v1/clients/{workspaces['agency']}/dashboard?days=7&refresh=true",
            headers=agency_headers,
        ).json()
        metrics = dashboard["metrics"]

        assert metrics["previous_matched_articles"] < metrics["matched_articles"]


class TestTheWindowBeforeThisOneIsCountedInFull:
    def test_a_busy_account_does_not_read_as_new(self, client, workspaces):
        """Asked for both windows at once and counted in Python, the
        read filled with this window's articles and found none older,
        so the agency's loudest account was reported as brand new."""
        from src.intelligence.triage import _previous_window_count

        session = main.SessionFactory()
        try:
            item = (
                session.query(ClientWatchlistItem)
                .filter(ClientWatchlistItem.label == "Alkaloid")
                .first()
            )
            since = utc_now() - datetime.timedelta(days=7)
            assert _previous_window_count(session, item, since, 7) == 6
        finally:
            session.close()


# ------------------------------------------------------ what the UI renders


def _source(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class TestWhatTheWorkspaceRenders:
    """Two failures the API cannot show: both are in the rendering."""

    def test_the_evidence_list_belongs_to_the_named_account(self):
        """It was built from every account's articles at once, under a
        line naming one client, headed "Evidence to attach"."""
        source = _source("frontend/src/clientWorkspaces.tsx")
        start = source.index("function prAgencyWorkflowStrategy")
        body = source[start:start + 2000]
        assert "const evidence" in body
        assert "accountName" in body, body[:600]
        assert "sourceBreakdown.flatMap" not in body, body[:600]

    def test_the_screening_desk_has_a_workspace_of_its_own(self):
        """It was offered in the client-type dropdown and given a full
        persona header promising risk scoring and due-diligence briefs,
        then rendered the unnamed fallback page."""
        source = _source("frontend/src/clientWorkspaces.tsx")
        for table in (
            "export function clientTabItems",
            "export function clientMetricLabels",
            "function personaWorkflowPlan",
            "function personaWorkspaceConfig",
        ):
            start = source.index(table)
            end = source.index("\n}", start)
            # Word-bounded: a near-miss key such as "_business_risk"
            # reads as present to a plain substring test.
            assert re.search(r"(?<![\w])business_risk\b", source[start:end]), table

    def test_a_reader_is_not_offered_a_response_pack(self):
        source = _source("frontend/src/cards.tsx")
        assert "onResponsePack && !readerMode" in source
        assert "onSaveCase && !readerMode" in source
        workspace = _source("frontend/src/clientWorkspaces.tsx")
        assert 'readerMode={clientDash.client.client_type === "diaspora"}' in workspace
