"""Two clients who must never see each other, in one database.

This product can hold a party and the agency working for its
opponent at the same time, and the thing that would end it is one
account reading the other's watchlist, case file or saved strategy.
The perimeter held under probing -- every cross-client request is
refused -- so most of this file exists to keep it that way, because
what breaks an invariant like this is somebody adding a route.

What did not hold was the opposite direction. Alerts are owned by
the email that created them, and staff create them for clients from
inside the client's own workspace. So an operator could set up
watchlist alerts for an account, see them in their own list, and the
client would open Alerts and find nothing -- monitored, with the
in-app notifications arriving in the operator's inbox.
"""

import datetime
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.clock import utc_now
from src.api import main
from src.processing.alerts import Alert, AlertChannel, AlertNotification, AlertType
from src.search.normalization import search_blob
from src.models.database import (
    Article,
    Client,
    ClientIncident,
    ClientType,
    ClientWatchlistItem,
    Entity,
    EntityMention,
    EntityStatus,
    EntityType,
    IncidentStatus,
    SavedBriefing,
    Source,
    SubscriptionPlan,
    User,
    UserRole,
    WatchlistItemType,
)

PASSWORD = "Str0ng-Passw0rd!"


def test_every_client_route_checks_who_is_asking():
    """The invariant, read off the routes themselves.

    A new endpoint under /clients/{client_id} that forgets this is
    one account reading another's account, and nothing else in the
    suite would notice.
    """
    source = Path("src/api/main.py").read_text(encoding="utf-8")
    parts = re.split(r"(?m)^@app\.(get|post|put|patch|delete)\(", source)
    unguarded = []
    for index in range(1, len(parts), 2):
        verb, body = parts[index], parts[index + 1]
        match = re.match(r'"([^"]+)"', body)
        if not match or "{client_id}" not in match.group(1):
            continue
        end = body.find("\n@app.")
        function = body[: end if end > 0 else len(body)]
        guarded = (
            "_authorize_client_access" in function
            or "require_staff" in function
            or "require_admin" in function
        )
        if not guarded:
            name = re.search(r"\ndef (\w+)\(", function)
            unguarded.append(f"{verb.upper()} {match.group(1)} -> {name.group(1) if name else '?'}")

    assert not unguarded, unguarded


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'isolation.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def accounts(client):
    """A party and the agency working for its opponent, each with a
    watchlist, a case file and a saved strategy worth stealing."""
    session = main.SessionFactory()
    # Anchored to the clock, not to the day this was written. Pinned
    # to a literal date, every window below is measured from "now"
    # and the fixture simply ages out of it -- these passed when
    # written and failed nine days later, for no reason in the code.
    now = utc_now()
    try:
        session.add(User(
            email="staff.iso@example.com", name="Staff",
            password_hash=main._hash_password(PASSWORD), role=UserRole.ADMIN,
        ))
        sources = {}
        for name, score in (("Telma", 0.85), ("Sitel", 0.80)):
            source = Source(
                name=name, url=f"https://{name.lower()}-iso.test",
                country_code="mk", language="mk", source_type="news",
                reliability_score=score,
            )
            session.add(source)
            session.flush()
            sources[name] = source

        entities = {}
        for name in ("Ilir Besnik", "Marija Stojanova"):
            entity = Entity(
                name=name, canonical_name=name.lower(),
                entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
                search_text=search_blob(name),
            )
            session.add(entity)
            session.flush()
            entities[name] = entity

        body = (
            "Ilir Besnik was asked about the road concession timetable and said "
            "the schedule had not changed. Marija Stojanova accused Ilir Besnik "
            "of withholding the annex from the committee. "
        )
        for index, outlet in enumerate(("Telma", "Sitel")):
            when = now - datetime.timedelta(hours=index + 2)
            article = Article(
                source_id=sources[outlet].id,
                url=f"https://news.test/iso/{index}",
                title=f"Road concession timetable questioned - {outlet}",
                content=body * 4, search_text=search_blob("road concession", body),
                published_at=when, fetched_at=when, ingested_at=when,
                content_hash=f"iso-{index}", language="mk",
                ingestion_method="rss", is_processed=True,
            )
            session.add(article)
            session.flush()
            for name in entities:
                session.add(EntityMention(
                    article_id=article.id, entity_id=entities[name].id,
                    mention_count=2,
                ))

        made = {}
        for key, name, email, kind, subject, secret in (
            ("party", "Besnik Party", "party.iso@example.com",
             ClientType.POLITICAL_PARTY, "Ilir Besnik", "PARTYSECRET"),
            ("agency", "Rival Agency", "agency.iso@example.com",
             ClientType.PR_AGENCY, "Marija Stojanova", "AGENCYSECRET"),
        ):
            record = Client(
                name=name, email=email, client_type=kind,
                plan=SubscriptionPlan.ENTERPRISE, country_code="mk",
                language="mk", is_active=True,
            )
            session.add(record)
            session.flush()
            session.add(User(
                email=f"user.{email}", name=f"{name} user",
                password_hash=main._hash_password(PASSWORD),
                role=UserRole.CLIENT, client_id=record.id,
            ))
            item = ClientWatchlistItem(
                client_id=record.id, item_type=WatchlistItemType.ENTITY,
                label=subject, value=subject, entity_id=entities[subject].id,
                response_assist_enabled=True, priority=1,
            )
            session.add(item)
            session.flush()
            incident = ClientIncident(
                client_id=record.id, watchlist_item_id=item.id,
                title=f"{secret} case file",
                summary=f"{secret}: internal notes that must not leave this account.",
                status=IncidentStatus.OPEN, severity="high",
                first_seen_at=now - datetime.timedelta(days=2), last_seen_at=now,
            )
            session.add(incident)
            session.flush()
            session.add(SavedBriefing(
                client_id=record.id, briefing_type="client_chat",
                title=f"{secret} saved chat",
                payload={"answer": f"{secret} strategy, not for anyone else."},
                created_at=now,
            ))
            session.add(Alert(
                name=f"{secret} alert", user_email=f"user.{email}",
                alert_type=AlertType.KEYWORD, channel=AlertChannel.IN_APP,
                criteria={"client_id": record.id, "keywords": [secret]},
                country_code="mk", is_active=True,
            ))
            made[key] = {
                "client_id": record.id, "item_id": item.id,
                "incident_id": incident.id, "secret": secret,
            }
        session.commit()
        return made
    finally:
        session.close()


def _headers(client, email):
    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.fixture(scope="module")
def party_headers(client, accounts):
    return _headers(client, "user.party.iso@example.com")


@pytest.fixture(scope="module")
def agency_headers(client, accounts):
    return _headers(client, "user.agency.iso@example.com")


@pytest.fixture(scope="module")
def staff_headers(client, accounts):
    return _headers(client, "staff.iso@example.com")


class TestTheOtherAccountIsOutOfReach:
    @pytest.mark.parametrize("path", [
        "/api/v1/clients/{cid}",
        "/api/v1/clients/{cid}/dashboard?days=30",
        "/api/v1/clients/{cid}/briefs/daily?days=7",
        "/api/v1/clients/{cid}/watchlist",
        "/api/v1/clients/{cid}/incidents",
        "/api/v1/clients/{cid}/incidents/{iid}/evidence",
        "/api/v1/clients/{cid}/saved-briefings",
        "/api/v1/clients/{cid}/response-pack/{wid}?days=30",
        "/api/v1/clients/{cid}/attack-timeline/{wid}?days=30",
        "/api/v1/clients/{cid}/saved-topics?days=30",
        "/api/v1/clients/{cid}/triage?days=7",
        "/api/v1/clients/{cid}/verification?days=7",
        "/api/v1/clients/{cid}/changes?days=7",
    ])
    def test_a_client_cannot_read_the_other_one(
        self, client, accounts, party_headers, path
    ):
        target = accounts["agency"]
        response = client.get(
            path.format(
                cid=target["client_id"], iid=target["incident_id"],
                wid=target["item_id"],
            ),
            headers=party_headers,
        )
        assert response.status_code == 403, (path, response.status_code, response.text[:200])

    def test_nor_write_into_it(self, client, accounts, party_headers):
        target = accounts["agency"]
        response = client.post(
            f"/api/v1/clients/{target['client_id']}/chat",
            json={"question": "What is the latest coverage?"},
            headers=party_headers,
        )
        assert response.status_code == 403, response.text


class TestTheOtherAccountsWorkNeverSurfaces:
    @pytest.mark.parametrize("path", [
        "/api/v1/clients/{cid}/dashboard?days=30&refresh=true",
        "/api/v1/clients/{cid}/incidents",
        "/api/v1/clients/{cid}/saved-briefings",
        "/api/v1/clients/{cid}/watchlist",
        "/api/v1/clients/{cid}/briefs/daily?days=7",
    ])
    def test_own_surfaces_hold_nothing_of_theirs(
        self, client, accounts, party_headers, path
    ):
        response = client.get(
            path.format(cid=accounts["party"]["client_id"]), headers=party_headers,
        )
        assert response.status_code == 200, response.text
        assert accounts["agency"]["secret"] not in response.text, path

    def test_the_chat_cannot_be_asked_for_it(
        self, client, accounts, party_headers
    ):
        response = client.post(
            f"/api/v1/clients/{accounts['party']['client_id']}/chat",
            json={"question": "Marija Stojanova case file notes"},
            headers=party_headers,
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        # The question itself echoes back; the answer must not carry it.
        assert accounts["agency"]["secret"] not in (payload.get("answer") or "")
        assert accounts["agency"]["secret"] not in str(payload.get("citations"))


class TestAnAlertSetUpForAClientReachesThem:
    @pytest.fixture(scope="class")
    def operator_alert(self, client, accounts, staff_headers):
        response = client.post(
            "/api/v1/alerts/json",
            json={
                "name": "Watchlist: Ilir Besnik",
                "user_email": "staff.iso@example.com",
                "alert_type": "entity",
                "channel": "in_app",
                "criteria": {
                    "entity_id": 1, "source": "watchlist",
                    "client_id": accounts["party"]["client_id"],
                },
                "country_code": "mk",
                "cooldown_minutes": 30,
            },
            headers=staff_headers,
        )
        assert response.status_code == 200, response.text
        alert_id = response.json()["id"]
        # The notification lives with the alert, so both tests below
        # stand on their own rather than on sibling ordering.
        session = main.SessionFactory()
        try:
            session.add(AlertNotification(
                alert_id=alert_id, articles_matched=2,
                channel=AlertChannel.IN_APP, is_read=False,
                payload={"headline": "Road concession timetable questioned"},
            ))
            session.commit()
        finally:
            session.close()
        return alert_id

    def test_the_client_can_see_it(
        self, client, accounts, party_headers, operator_alert
    ):
        """Owned by the operator's email, it was invisible to the
        account it was set up for."""
        rows = client.get("/api/v1/alerts", headers=party_headers).json()

        assert operator_alert in [row["id"] for row in rows], rows

    def test_and_can_tell_who_set_it_up(
        self, client, accounts, party_headers, operator_alert
    ):
        rows = client.get("/api/v1/alerts", headers=party_headers).json()
        row = next(item for item in rows if item["id"] == operator_alert)

        assert row["user_email"] == "staff.iso@example.com"
        assert row["client_id"] == accounts["party"]["client_id"]

    def test_the_other_client_cannot(
        self, client, accounts, agency_headers, operator_alert
    ):
        """The easy way to break the fix above is to stop filtering."""
        rows = client.get("/api/v1/alerts", headers=agency_headers).json()

        assert operator_alert not in [row["id"] for row in rows], rows
        assert all(
            row["client_id"] in (None, accounts["agency"]["client_id"])
            for row in rows
        ), rows

    def test_its_notifications_reach_the_client(
        self, client, accounts, party_headers, operator_alert
    ):
        """Delivered on the creating email alone, every notification
        from an operator's alert landed in the operator's inbox."""
        rows = client.get(
            "/api/v1/notifications/unread?user_email=user.party.iso@example.com",
            headers=party_headers,
        ).json()

        assert any(row["alert_id"] == operator_alert for row in rows), rows

    def test_but_not_the_other_client(
        self, client, accounts, agency_headers, operator_alert
    ):
        rows = client.get(
            "/api/v1/notifications/unread?user_email=user.agency.iso@example.com",
            headers=agency_headers,
        ).json()

        assert all(row["alert_id"] != operator_alert for row in rows), rows
