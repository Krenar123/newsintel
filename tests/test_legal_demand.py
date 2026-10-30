"""Where a lawyer's first hour should go.

The library already said which required areas are covered, a research
lead, or missing. That answers what is absent but treats every absence
as equally urgent -- election-conduct law scores the same as
anti-corruption law when the corpus holds two election stories and
eighty corruption allegations.

Counsel time is an external gate that cannot be worked around, so
spending the first hour of it on the area nobody is being accused under
is a real loss. These tests pin the join between what the library holds
and what the product keeps needing.
"""

import pytest

from src.intelligence.legal_demand import (
    CATEGORY_TO_COVERAGE,
    build_legal_priorities,
)


def area(key, label=None, status="missing", total=0, verified=0):
    return {
        "key": key,
        "label": label or key.replace("_", " "),
        "status": status,
        "total_references": total,
        "official_or_verified": verified,
    }


def build(areas, demand=None, assigned=None, days=30):
    return build_legal_priorities(areas, demand or {}, assigned, days)


def row(result, key):
    found = [item for item in result["areas"] if item["key"] == key]
    assert found, [item["key"] for item in result["areas"]]
    return found[0]


def test_an_area_nobody_is_accused_under_does_not_outrank_one_in_use():
    """The whole point: absence alone is not urgency."""
    result = build(
        [area("elections_campaigns"), area("anti_corruption")],
        demand={"corruption": 80},
    )

    assert result["areas"][0]["key"] == "anti_corruption"
    assert row(result, "elections_campaigns")["priority"] == 0


def test_a_covered_area_scores_nothing_however_loud_it_is():
    result = build(
        [area("anti_corruption", status="covered", total=3, verified=2)],
        demand={"corruption": 500},
    )

    assert row(result, "anti_corruption")["state"] == "covered"
    assert row(result, "anti_corruption")["priority"] == 0


def test_an_unbacked_area_outranks_an_unverified_one_at_equal_demand():
    """A starter card is worse than a reference counsel has not reached."""
    result = build(
        [area("anti_corruption"), area("criminal_procedure", status="research_lead", total=1)],
        demand={"corruption": 10, "crime_legal": 10},
    )

    assert result["areas"][0]["key"] == "anti_corruption"


def test_work_already_with_counsel_is_discounted_not_zeroed():
    """The gap is still open today, so it stays on the list below the
    areas nobody has started."""
    result = build(
        [area("anti_corruption", status="research_lead", total=1)],
        demand={"corruption": 10},
        assigned={"anti_corruption"},
    )
    anti = row(result, "anti_corruption")

    assert anti["state"] == "assigned"
    assert 0 < anti["priority"] < 10 * 2
    assert "worth chasing" in anti["what_to_ask_counsel"]


def test_two_allegation_categories_can_feed_one_legal_area():
    """Corruption and nepotism both land on anti-corruption law."""
    result = build([area("anti_corruption")], demand={"corruption": 5, "ethics_nepotism": 4})

    assert row(result, "anti_corruption")["demand"] == 9


def test_a_category_with_no_legal_dimension_is_ignored():
    result = build([area("anti_corruption")], demand={"competence": 50})

    assert row(result, "anti_corruption")["demand"] == 0
    assert "competence" not in CATEGORY_TO_COVERAGE


def test_the_scope_line_for_an_unbacked_area_says_what_was_lost():
    result = build([area("anti_corruption", label="Anti-corruption")], demand={"corruption": 7})
    text = row(result, "anti_corruption")["what_to_ask_counsel"]

    assert "Ask counsel for the controlling text" in text
    assert "7 detected allegation(s)" in text
    assert "answered from a starter card" in text


def test_the_scope_line_for_an_unverified_area_asks_for_confirmation():
    result = build(
        [area("defamation_media", label="Defamation", status="research_lead", total=2)],
        demand={"personal_attack": 3},
    )
    text = row(result, "defamation_media")["what_to_ask_counsel"]

    assert "confirm the exact official text and effective date" in text


def test_a_covered_area_asks_for_nothing():
    result = build([area("anti_corruption", status="covered", verified=1)], demand={"corruption": 9})

    assert "No request needed" in row(result, "anti_corruption")["what_to_ask_counsel"]


def test_the_headline_names_the_area_and_the_cost():
    result = build(
        [area("anti_corruption", label="Anti-corruption"), area("elections_campaigns")],
        demand={"corruption": 42},
    )

    assert result["headline"] == (
        "Anti-corruption is the most-used area with nothing behind it: "
        "42 allegation(s) in 30 days."
    )
    assert result["unbacked_in_use"] == 1


def test_a_library_that_covers_everything_in_use_says_so():
    result = build(
        [area("anti_corruption", status="covered", verified=1), area("elections_campaigns")],
        demand={"corruption": 42},
    )

    assert result["headline"] == "Every legal area being used has a signed-off reference."


def test_a_quiet_window_is_not_an_alarm():
    result = build([area("anti_corruption"), area("elections_campaigns")], demand={})

    assert "No allegations with a legal dimension" in result["headline"]
    assert result["unbacked_in_use"] == 0


def test_the_order_is_stable_when_nothing_distinguishes_two_areas():
    first = build([area("b_area"), area("a_area")], demand={})
    second = build([area("a_area"), area("b_area")], demand={})

    assert [r["key"] for r in first["areas"]] == [r["key"] for r in second["areas"]]


def test_the_note_refuses_to_sound_like_legal_advice():
    note = build([], {})["note"]

    assert "not a legal opinion" in note
    assert "does not make any area citable" in note


class TestThroughTheLegalReport:
    """Demand has to come from real detections and supply from the
    library's own coverage rows, or the panel and this disagree."""

    @pytest.fixture(scope="class")
    def api(self, tmp_path_factory):
        from fastapi.testclient import TestClient
        from config import settings
        from src.api import main

        url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'legal_demand.db'}"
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
                email="legal@example.com", name="Legal",
                password_hash=main._hash_password("Str0ng-Passw0rd!"),
                role=UserRole.ADMIN,
            ))
            session.commit()
        finally:
            session.close()
        login = api.post("/api/v1/auth/login", json={
            "email": "legal@example.com", "password": "Str0ng-Passw0rd!",
        })
        assert login.status_code == 200, login.text
        return login.json()["access_token"]

    @pytest.fixture(scope="class")
    def corpus(self, api):
        """Corruption allegations and nothing about elections."""
        import datetime as dt

        from src.clock import utc_now
        from src.api import main
        from src.models.database import Article, Source

        session = main.SessionFactory()
        try:
            source = Source(name="Telma", url="https://telma.test", country_code="mk",
                            language="mk", source_type="news", reliability_score=0.8)
            session.add(source)
            session.flush()
            for index in range(4):
                when = utc_now() - dt.timedelta(days=index + 1)
                session.add(Article(
                    source_id=source.id, url=f"https://telma.test/l{index}",
                    title="Opposition alleges corruption in the tender",
                    content="Critics allege corruption and bribery in the public procurement tender.",
                    search_text="corruption tender bribery",
                    published_at=when, fetched_at=when, ingested_at=when,
                    content_hash=f"legal-{index}", language="mk", ingestion_method="rss",
                ))
            session.commit()
        finally:
            session.close()
        return True

    def _report(self, api, staff):
        response = api.get(
            "/api/v1/admin/legal/quality?country_code=mk",
            headers={"Authorization": f"Bearer {staff}"},
        )
        assert response.status_code == 200, response.text
        return response.json()

    def test_the_report_ranks_counsel_work(self, api, staff, corpus):
        body = self._report(api, staff)

        assert "counsel_priorities" in body
        assert body["counsel_priorities"]["areas"]

    def test_the_area_being_used_outranks_the_one_that_is_not(self, api, staff, corpus):
        """An empty library makes every area missing; only demand can
        separate them, which is the whole point."""
        areas = self._report(api, staff)["counsel_priorities"]["areas"]
        ranked = [row["key"] for row in areas]

        assert ranked[0] == "anti_corruption", ranked
        assert areas[0]["demand"] > 0
        assert all(row["demand"] == 0 for row in areas if row["key"] == "elections_campaigns")

    def test_the_headline_is_promoted_into_the_recommendations(self, api, staff, corpus):
        body = self._report(api, staff)

        assert body["recommendations"][0] == body["counsel_priorities"]["headline"]

    def test_adding_a_signed_off_reference_clears_the_priority(self, api, staff, corpus):
        from src.api import main
        from src.models.database import LegalDocument, LegalSourceStatus

        session = main.SessionFactory()
        try:
            session.add(LegalDocument(
                title="Law on Prevention of Corruption and Conflict of Interest",
                country_code="mk", legal_area="Anti-corruption and conflict of interest",
                source_status=LegalSourceStatus.LAWYER_VERIFIED,
                summary="Counsel-reviewed reference on corruption and public office.",
                confidence_score=0.9,
            ))
            session.commit()
        finally:
            session.close()

        body = self._report(api, staff)
        anti = [r for r in body["counsel_priorities"]["areas"] if r["key"] == "anti_corruption"][0]

        assert anti["state"] == "covered"
        assert anti["priority"] == 0
        assert body["counsel_priorities"]["unbacked_in_use"] == 0
