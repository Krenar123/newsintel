"""A political figure asks whether this is new, not how bad it is.

Severity ranking puts last week's large story above this morning's new
one. For a figure that is backwards in a specific, costly way: a
returning accusation has to be answered consistently with whatever was
said the first time, because a changed line becomes the story, while a
new one has no earlier statement to contradict. Only a comparison with
the previous window can tell those apart.
"""

import pytest

from src.intelligence.figure_changes import (
    NAMING_CONFIDENCE,
    build_attack_change_report,
    defends_one_name,
)
from src.models.database import Client, ClientType, SubscriptionPlan

DAYS = 7


def detail(categories, attacker="Venko Filipce", outlet="Telma",
           confidence=0.9, title="Headline", published_at="2026-10-28T09:00:00"):
    return {
        "categories": list(categories),
        "attacker": attacker,
        "reported_by": outlet,
        "confidence": confidence,
        "title": title,
        "url": f"https://news.test/{title.lower().replace(' ', '-')}",
        "published_at": published_at,
    }


def items(*details):
    return [{"attack_details": list(details)}] if details else []


def report(current, previous, days=DAYS):
    return build_attack_change_report(current, previous, days)


def line(result, theme):
    found = [row for row in result["lines"] if row["theme"] == theme]
    assert found, f"{theme} missing from {[r['theme'] for r in result['lines']]}"
    return found[0]


def test_only_a_figure_gets_this_report():
    def client(client_type):
        return Client(name="x", email="x@example.com", client_type=client_type,
                      plan=SubscriptionPlan.PRO, country_code="mk")

    assert defends_one_name(client(ClientType.POLITICAL_FIGURE))
    assert not defends_one_name(client(ClientType.PR_AGENCY))
    assert not defends_one_name(client(ClientType.POLITICAL_PARTY))


def test_an_accusation_absent_before_is_new():
    result = report(items(detail(["corruption"])), items(detail(["nepotism"])))

    assert line(result, "corruption")["state"] == "new"
    assert "no earlier statement to stay consistent with" in line(result, "corruption")["what_it_means"]


def test_the_same_accusation_at_the_same_level_is_recurring():
    result = report(items(detail(["corruption"])), items(detail(["corruption"])))

    assert line(result, "corruption")["state"] == "recurring"
    assert "a changed line becomes the story" in line(result, "corruption")["what_it_means"]


def test_more_coverage_than_before_is_escalating():
    result = report(
        items(detail(["corruption"], title="A"), detail(["corruption"], title="B")),
        items(detail(["corruption"], title="C")),
    )

    assert line(result, "corruption")["state"] == "escalating"


def test_a_new_outlet_escalates_even_at_the_same_volume():
    """Reaching an outlet that had not carried it is a change worth
    telling the figure about, even when the count is flat."""
    result = report(
        items(detail(["corruption"], outlet="Sitel")),
        items(detail(["corruption"], outlet="Telma")),
    )
    row = line(result, "corruption")

    assert row["state"] == "escalating"
    assert row["new_outlets"] == ["Sitel"]
    assert "had not carried it before" in row["what_it_means"]


def test_an_accusation_that_stopped_is_reported_as_quiet():
    result = report(items(detail(["nepotism"])), items(detail(["corruption"])))
    row = line(result, "corruption")

    assert row["state"] == "quiet"
    assert row["article_count"] == 0
    assert "Nothing to answer unless it returns" in row["what_it_means"]


def test_a_new_attacker_on_an_old_theme_is_named():
    result = report(
        items(detail(["corruption"], attacker="Nova Osoba")),
        items(detail(["corruption"], attacker="Venko Filipce")),
    )
    row = line(result, "corruption")

    assert row["new_attackers"] == ["Nova Osoba"]


def test_a_low_confidence_attacker_is_not_named():
    """Answering the wrong person by name is worse than answering the
    theme, so a weak extraction stays out of the attacker list."""
    result = report(
        items(detail(["corruption"], attacker="Maybe Someone",
                     confidence=NAMING_CONFIDENCE - 0.1)),
        [],
    )
    row = line(result, "corruption")

    assert row["attackers"] == []
    assert row["article_count"] == 1


def test_new_lines_come_before_everything_else():
    result = report(
        items(
            detail(["corruption"], title="A"), detail(["corruption"], title="B"),
            detail(["corruption"], title="C"), detail(["nepotism"], title="D"),
        ),
        items(detail(["corruption"], title="E")),
    )

    assert [row["state"] for row in result["lines"]][:2] == ["new", "escalating"]
    assert result["lines"][0]["theme"] == "nepotism"


def test_the_headline_says_what_is_new_and_where():
    result = report(
        items(detail(["corruption"], outlet="Telma")),
        [],
    )

    assert result["headline"] == "New line of attack this period: corruption from Telma."
    assert result["new_lines"] == 1


def test_the_headline_reports_spread_when_nothing_is_new():
    result = report(
        items(detail(["corruption"], title="A"), detail(["corruption"], title="B")),
        items(detail(["corruption"], title="C")),
    )

    assert "corruption is spreading" in result["headline"]


def test_a_steady_week_says_so():
    result = report(items(detail(["corruption"])), items(detail(["corruption"])))

    assert "No new lines of attack" in result["headline"]


def test_a_silent_week_says_so():
    result = report([], items(detail(["corruption"])))

    assert "Everything tracked has gone quiet" in result["headline"]


def test_no_attack_language_at_all_is_not_an_error():
    result = report([], [])

    assert result["lines"] == []
    assert "No attack language matched" in result["headline"]


def test_the_latest_item_is_carried_for_the_click_through():
    result = report(
        items(
            detail(["corruption"], title="Older", published_at="2026-10-25T09:00:00"),
            detail(["corruption"], title="Newer", published_at="2026-10-29T09:00:00"),
        ),
        [],
    )
    row = line(result, "corruption")

    assert row["latest_headline"] == "Newer"
    assert row["latest_url"].endswith("newer")


def test_an_article_with_two_themes_counts_under_both():
    """One article alleging two things is two lines of attack to answer,
    not one."""
    result = report(items(detail(["corruption", "nepotism"])), [])

    assert {row["theme"] for row in result["lines"]} == {"corruption", "nepotism"}
    assert all(row["state"] == "new" for row in result["lines"])


def test_the_note_admits_what_the_naming_rests_on():
    note = report([], [])["note"]

    assert "60% confident" in note
    assert "open the article before answering anyone by name" in note


class TestThroughTheEndpoint:
    """The window arithmetic only shows up against a real database."""

    @pytest.fixture(scope="class")
    def api(self, tmp_path_factory):
        from fastapi.testclient import TestClient
        from config import settings
        from src.api import main

        url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'changes_api.db'}"
        original = settings.database_url
        settings.database_url = url
        with TestClient(main.app) as client:
            yield client
        settings.database_url = original

    @pytest.fixture(scope="class")
    def world(self, api):
        import datetime as dt

        from src.clock import utc_now
        from src.api import main
        from src.models.database import (
            Article, ClientWatchlistItem, Entity, EntityMention, EntityStatus,
            EntityType, Source, User, UserRole, WatchlistItemType,
        )

        session = main.SessionFactory()
        made = {}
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

            for key, client_type in (("figure", ClientType.POLITICAL_FIGURE),
                                     ("agency", ClientType.PR_AGENCY)):
                record = Client(name=f"{key} account", email=f"{key}@example.com",
                                client_type=client_type, plan=SubscriptionPlan.PRO,
                                country_code="mk")
                session.add(record)
                session.flush()
                session.add(User(email=f"{key}.user@example.com", name=key,
                                 password_hash=main._hash_password("Str0ng-Passw0rd!"),
                                 role=UserRole.CLIENT, client_id=record.id))
                made[key] = record.id

            session.add(ClientWatchlistItem(
                client_id=made["figure"], item_type=WatchlistItemType.ENTITY,
                label="Hristijan Mickoski", value="Hristijan Mickoski",
                entity_id=target.id, response_assist_enabled=True, priority=1,
            ))
            session.flush()

            now = utc_now()
            # One accusation 2 days ago (inside a 7-day window) and the
            # same one 10 days ago (inside the window before it).
            for index, days_ago in enumerate((2, 10)):
                when = now - dt.timedelta(days=days_ago)
                article = Article(
                    source_id=source.id, url=f"https://telma.test/story-{index}",
                    title="Filipce accused Mickoski of corruption",
                    content="Venko Filipce accused Hristijan Mickoski of corruption in office.",
                    search_text="filipce mickoski corruption",
                    published_at=when, fetched_at=when, ingested_at=when,
                    content_hash=f"changes-{index}", language="mk", ingestion_method="rss",
                )
                session.add(article)
                session.flush()
                for entity in (target, attacker):
                    session.add(EntityMention(article_id=article.id, entity_id=entity.id,
                                              mention_count=1))
            session.commit()
        finally:
            session.close()
        return made

    def _get(self, api, key, client_id, days=7):
        login = api.post("/api/v1/auth/login", json={
            "email": f"{key}.user@example.com", "password": "Str0ng-Passw0rd!",
        })
        assert login.status_code == 200, login.text
        return api.get(
            f"/api/v1/clients/{client_id}/changes?days={days}",
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        )

    def test_a_figure_gets_the_report(self, api, world):
        response = self._get(api, "figure", world["figure"])

        assert response.status_code == 200, response.text
        assert response.json()["window_days"] == 7

    def test_the_previous_window_excludes_this_one(self, api, world):
        """The previous-window query spans both windows, so without
        filtering, every line would look like it had been there before --
        and a genuinely new accusation would read as recurring."""
        body = self._get(api, "figure", world["figure"]).json()
        corruption = [row for row in body["lines"] if row["theme"] == "corruption"]

        assert corruption, body["lines"]
        assert corruption[0]["article_count"] == 1
        assert corruption[0]["previous_article_count"] == 1
        assert corruption[0]["state"] == "recurring"

    def test_a_window_with_no_history_reports_the_line_as_new(self, api, world):
        """Two days of history has nothing before it, so the same
        accusation must come back as new rather than recurring."""
        body = self._get(api, "figure", world["figure"], days=3).json()
        corruption = [row for row in body["lines"] if row["theme"] == "corruption"]

        assert corruption[0]["state"] == "new"
        assert corruption[0]["previous_article_count"] == 0

    def test_a_client_who_is_not_the_story_is_told_it_does_not_apply(self, api, world):
        response = self._get(api, "agency", world["agency"])

        assert response.status_code == 400
        assert "own name is the coverage" in response.json()["detail"]

    def test_the_report_needs_a_token(self, api, world):
        assert api.get(
            f"/api/v1/clients/{world['figure']}/changes"
        ).status_code in (401, 403)
