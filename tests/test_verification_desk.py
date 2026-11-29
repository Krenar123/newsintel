"""A journalist asks what they would be taking on trust.

Counting sources answers the wrong question. Five portals running the
same copy within twenty minutes is one story, and a desk that ranks by
source count puts it at the top as the best-supported item on the page.
These tests pin the distinction the desk exists to make.
"""

import datetime

import pytest

from src.clock import utc_now
from src.intelligence.verification import (
    INDEPENDENT_GAP_MINUTES,
    build_verification_desk,
    does_own_reporting,
)
from src.models.database import Client, ClientType, SubscriptionPlan

FIRST = utc_now() - datetime.timedelta(hours=6)


def source(name, minutes_after=0, reliability=0.8, source_type="news", articles=1):
    return {
        "source_id": abs(hash(name)) % 10_000,
        "source_name": name,
        "source_type": source_type,
        "reliability_score": reliability,
        "article_count": articles,
        "first_published_at": FIRST + datetime.timedelta(minutes=minutes_after),
        "latest_published_at": FIRST + datetime.timedelta(minutes=minutes_after + 10),
    }


def cluster(title, breakdown, **overrides):
    base = {
        "id": abs(hash(title)) % 10_000,
        "title": title,
        "summary": f"{title} summary",
        "article_count": sum(row["article_count"] for row in breakdown),
        "aggregator_source_count": sum(
            1 for row in breakdown if row["source_type"] == "aggregator"
        ),
        "average_reliability": 0.8,
        "spread_hours": 4.0,
        "first_published_at": FIRST,
        "last_published_at": FIRST + datetime.timedelta(hours=4),
        "source_breakdown": breakdown,
    }
    base.update(overrides)
    return base


def desk(*clusters, days=7):
    return build_verification_desk(list(clusters), days)


def only(result):
    assert len(result["stories"]) == 1
    return result["stories"][0]


def test_only_clients_who_publish_get_the_desk():
    def client(client_type):
        return Client(name="x", email="x@example.com", client_type=client_type,
                      plan=SubscriptionPlan.PRO, country_code="mk")

    assert does_own_reporting(client(ClientType.JOURNALIST))
    assert does_own_reporting(client(ClientType.MEDIA_ANALYST))
    assert not does_own_reporting(client(ClientType.POLITICAL_FIGURE))
    assert not does_own_reporting(client(ClientType.PR_AGENCY))


def test_one_outlet_means_confirm_it_yourself():
    story = only(desk(cluster("Tender claim", [source("Telma")])))

    assert story["verdict"] == "confirm_first"
    assert "Only Telma is reporting this" in story["why"]
    assert "attribute it to Telma" in story["what_to_check"]


def test_a_burst_of_copies_is_not_corroboration():
    """The case the desk exists for: four outlets, one story."""
    story = only(desk(cluster("Minister resigns", [
        source("Telma", 0),
        source("Sitel", 8),
        source("Kanal5", 15),
        source("Alsat", 21),
    ])))

    assert story["verdict"] == "check_attribution"
    assert "syndication looks like" in story["why"]
    assert story["independent_sources"] == []
    assert len(story["same_moment_sources"]) == 4


def test_outlets_that_published_later_count_as_their_own_work():
    gap = INDEPENDENT_GAP_MINUTES
    story = only(desk(cluster("Budget dispute", [
        source("Telma", 0),
        source("Sitel", gap + 30),
        source("Kanal5", gap + 180),
    ])))

    assert story["verdict"] == "safe_to_cite"
    assert sorted(story["independent_sources"]) == ["Kanal5", "Sitel"]
    assert story["same_moment_sources"] == ["Telma"]


def test_a_corroborated_story_is_not_told_it_needs_one_more():
    """The reason has to match the verdict. It did not: a safe story fell
    through to the "one more would make this solid" line written for the
    story that is one short, which reads as a warning on a clean row.
    Found by reading the output, not by a test -- hence this one."""
    gap = INDEPENDENT_GAP_MINUTES
    story = only(desk(cluster("Budget dispute", [
        source("Telma", 0),
        source("Sitel", gap + 30),
        source("Kanal5", gap + 180),
    ])))

    assert "One more" not in story["why"]
    assert "Telma reported this first" in story["why"]
    assert "Sitel" in story["why"] and "Kanal5" in story["why"]


@pytest.mark.parametrize("verdict,placements", [
    ("confirm_first", [("A", 0)]),
    ("check_attribution", [("A", 0), ("B", 5), ("C", 9)]),
    ("safe_to_cite", [("A", 0), ("B", INDEPENDENT_GAP_MINUTES + 10),
                      ("C", INDEPENDENT_GAP_MINUTES + 60)]),
])
def test_every_verdict_has_a_reason_written_for_it(verdict, placements):
    """A reason that belongs to another verdict is worse than none: it
    tells the reader to do something the verdict says is unnecessary."""
    story = only(desk(cluster("Story", [source(n, m) for n, m in placements])))

    assert story["verdict"] == verdict
    assert story["why"] and story["what_to_check"]
    # The phrases that belong to exactly one verdict must not appear
    # under any other.
    owned = {
        "confirm_first": "Nothing here confirms it",
        "check_attribution": None,
        "safe_to_cite": "had time to check it",
    }[verdict]
    for other, phrase in (("confirm_first", "Nothing here confirms it"),
                          ("safe_to_cite", "had time to check it")):
        if other != verdict:
            assert phrase not in story["why"], f"{verdict} reused {other}'s reason"
    if owned:
        assert owned in story["why"]


def test_one_late_follower_is_not_enough_yet():
    story = only(desk(cluster("Court filing", [
        source("Telma", 0),
        source("Sitel", INDEPENDENT_GAP_MINUTES + 10),
    ])))

    assert story["verdict"] == "check_attribution"
    assert "One more would make this solid" in story["why"]


def test_weak_outlets_agreeing_is_not_corroboration():
    story = only(desk(cluster("Rumoured deal", [
        source("Portal A", 0, reliability=0.3),
        source("Portal B", INDEPENDENT_GAP_MINUTES + 20, reliability=0.3),
        source("Portal C", INDEPENDENT_GAP_MINUTES + 90, reliability=0.3),
    ], average_reliability=0.3)))

    assert story["verdict"] == "check_attribution"
    assert "Weak outlets agreeing with each other is not corroboration" in story["why"]


def test_aggregators_do_not_count_as_a_second_newsroom():
    """Re-indexing someone's page is spread, not confirmation -- but it is
    worth telling the journalist the thin story is already travelling."""
    story = only(desk(cluster("Leaked memo", [
        source("Telma", 0),
        source("Time.mk", 30, source_type="aggregator"),
        source("Vesti", 45, source_type="aggregator"),
    ])))

    assert story["verdict"] == "confirm_first"
    assert story["original_source_count"] == 1
    assert story["aggregator_source_count"] == 2
    assert "picked up by 2 aggregator(s)" in story["why"]


def test_a_source_updating_its_own_story_is_still_one_source():
    """Its later article must not make an outlet a late confirmer of
    itself, which is what using the latest timestamp would do."""
    originator = source("Telma", 0, articles=3)
    originator["latest_published_at"] = FIRST + datetime.timedelta(hours=5)

    story = only(desk(cluster("Rolling story", [originator])))

    assert story["verdict"] == "confirm_first"
    assert story["independent_sources"] == []


def test_the_thinnest_story_travelling_furthest_comes_first():
    solid = cluster("Confirmed story", [
        source("Telma", 0), source("Sitel", INDEPENDENT_GAP_MINUTES + 30),
        source("Kanal5", INDEPENDENT_GAP_MINUTES + 60),
    ])
    quiet_rumour = cluster("Quiet rumour", [source("Portal A")])
    loud_rumour = cluster("Loud rumour", [
        source("Portal B", 0, articles=9),
        source("Time.mk", 20, source_type="aggregator"),
    ])

    titles = [row["title"] for row in desk(solid, quiet_rumour, loud_rumour)["stories"]]

    assert titles == ["Loud rumour", "Quiet rumour", "Confirmed story"]


def test_the_headline_names_what_to_open_first():
    result = desk(
        cluster("Solid", [source("Telma", 0), source("Sitel", INDEPENDENT_GAP_MINUTES + 30),
                          source("Kanal5", INDEPENDENT_GAP_MINUTES + 60)]),
        cluster("Shaky", [source("Portal A")]),
    )

    assert result["headline"] == "1 of 2 stories rest on a single outlet. Start with Shaky."
    assert result["needs_confirmation"] == 1
    assert result["safe_to_cite"] == 1


def test_a_clean_morning_says_so():
    result = desk(cluster("Solid", [
        source("Telma", 0),
        source("Sitel", INDEPENDENT_GAP_MINUTES + 30),
        source("Kanal5", INDEPENDENT_GAP_MINUTES + 60),
    ]))

    assert "independent corroboration" in result["headline"]
    # The desk is read by people who write for a living; "All 1 matched
    # stories" was the first line they saw.
    assert "1 matched stories" not in result["headline"]
    assert "1 stories" not in result["headline"]


def test_no_matched_stories_is_not_an_error():
    result = desk()

    assert result["stories"] == []
    assert "nothing to verify yet" in result["headline"]


def test_the_note_admits_the_heuristic():
    """Timing cannot see a phone call. Saying so is part of the product."""
    note = desk()["note"]

    assert str(INDEPENDENT_GAP_MINUTES) in note
    assert "signal, not proof" in note


def test_a_cluster_with_no_first_timestamp_is_treated_as_same_moment():
    """Unknown timing must not be read as independence."""
    story = only(desk(cluster("Undated", [
        source("Telma", 0), source("Sitel", 600),
    ], first_published_at=None)))

    assert story["verdict"] == "check_attribution"
    assert story["independent_sources"] == []


class TestThroughTheEndpoint:
    @pytest.fixture(scope="class")
    def api(self, tmp_path_factory):
        from fastapi.testclient import TestClient
        from config import settings
        from src.api import main

        url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'verification_api.db'}"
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
                ("reporter", ClientType.JOURNALIST),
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

    def _get(self, api, key, client_id):
        login = api.post("/api/v1/auth/login", json={
            "email": f"{key}.user@example.com", "password": "Str0ng-Passw0rd!",
        })
        assert login.status_code == 200, login.text
        return api.get(
            f"/api/v1/clients/{client_id}/verification?days=7",
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        )

    def test_a_reporter_gets_the_desk(self, api, accounts):
        response = self._get(api, "reporter", accounts["reporter"])

        assert response.status_code == 200, response.text
        assert response.json()["window_days"] == 7
        assert response.json()["headline"]

    def test_a_client_who_does_not_publish_is_told_it_does_not_apply(self, api, accounts):
        response = self._get(api, "figure", accounts["figure"])

        assert response.status_code == 400
        assert "own reporting" in response.json()["detail"]

    def test_the_desk_needs_a_token(self, api, accounts):
        assert api.get(
            f"/api/v1/clients/{accounts['reporter']}/verification"
        ).status_code in (401, 403)


def test_every_client_type_gets_its_own_recommended_action():
    """A journalist used to fall through to the generic advice, because
    the dispatch named media_analyst and forgot the role beside it.

    This read the function's own source with a regex looking for
    `client.client_type == ClientType.X`, which stopped matching the
    day the if/elif chain became a lookup table -- a guard that failed
    because the code it guards was tidied. The table is at module
    scope now and this asserts against the table.
    """
    from src.api import main
    from src.models.database import ClientType
    from src.phrasebook import PHRASES

    expected = {
        ClientType.POLITICAL_PARTY, ClientType.POLITICAL_FIGURE,
        ClientType.PR_AGENCY, ClientType.JOURNALIST,
        ClientType.MEDIA_ANALYST, ClientType.BUSINESS_RISK,
        ClientType.DIASPORA,
    }

    assert set(main.BRIEF_NEXT_STEP) == expected, (
        "roles without their own next step: "
        f"{expected - set(main.BRIEF_NEXT_STEP)}"
    )
    # Distinct advice, not seven names pointing at one sentence.
    assert len(set(main.BRIEF_NEXT_STEP.values())) == len(expected)
    for key in main.BRIEF_NEXT_STEP.values():
        assert key in PHRASES, key
