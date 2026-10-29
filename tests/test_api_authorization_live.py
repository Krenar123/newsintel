"""End-to-end checks that protected routes actually reject anonymous callers."""

import datetime

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.api import main
from src.models.database import (
    Client,
    ClientType,
    Report,
    ReportFormat,
    SubscriptionPlan,
    User,
    UserRole,
)


PROTECTED_READS = [
    "/api/v1/articles",
    "/api/v1/entities",
    "/api/v1/trends",
    "/api/v1/categories",
    "/api/v1/narratives",
    "/api/v1/story-clusters",
    "/api/v1/story-spread",
    "/api/v1/risk/political",
    "/api/v1/briefs/daily",
    "/api/v1/timeline/daily",
    "/api/v1/sources/stats",
    "/api/v1/countries",
    "/api/v1/topics/briefing?q=budget",
    "/api/v1/articles/1",
    "/api/v1/entities/1/articles",
    "/api/v1/entities/1/related",
    "/api/v1/entities/1/briefing",
    "/api/v1/entities/1/sentiment",
    "/api/v1/notifications/unread?user_email=someone@example.com",
]


@pytest.fixture(scope="module")
def client(tmp_path_factory, request):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'test.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def session(client):
    db = main.SessionFactory()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module")
def clients_and_reports(session):
    """Two clients, each with a user and a report generated for them."""
    created = {}
    for index, name in enumerate(("Alpha", "Beta"), start=1):
        record = Client(
            name=name,
            email=f"{name.lower()}@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.PRO,
            country_code="mk",
        )
        session.add(record)
        session.flush()
        user = User(
            email=f"user{index}@example.com",
            name=f"{name} User",
            password_hash=main._hash_password("Str0ng-Passw0rd!"),
            role=UserRole.CLIENT,
            client_id=record.id,
        )
        report = Report(
            title=f"{name} briefing",
            country_code="mk",
            format=ReportFormat.PDF,
            categories_filter={"client_id": record.id},
            date_from=datetime.datetime(2026, 1, 1),
            date_to=datetime.datetime(2026, 1, 7),
            file_path="/nonexistent/report.pdf",
        )
        session.add_all([user, report])
        session.flush()
        created[name] = {"client": record, "user": user, "report": report}
    session.commit()
    return created


def _token(client, email: str) -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Str0ng-Passw0rd!"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


@pytest.mark.parametrize("path", PROTECTED_READS)
def test_anonymous_read_is_rejected(client, path):
    assert client.get(path).status_code == 401


def test_anonymous_report_generation_is_rejected(client):
    response = client.post("/api/v1/reports/generate", json={"country_code": "mk"})
    assert response.status_code == 401


def test_anonymous_report_download_is_rejected(client, clients_and_reports):
    report_id = clients_and_reports["Alpha"]["report"].id
    assert client.get(f"/api/v1/reports/{report_id}/download").status_code == 401


def test_anonymous_notification_read_is_rejected(client):
    assert client.post("/api/v1/notifications/1/read").status_code == 401


def test_invalid_token_is_rejected(client):
    response = client.get(
        "/api/v1/articles", headers={"Authorization": "Bearer not-a-real-token"}
    )
    assert response.status_code == 401


def test_health_stays_public(client):
    assert client.get("/health").status_code == 200


def test_authenticated_client_can_read_articles(client, clients_and_reports):
    token = _token(client, "user1@example.com")
    response = client.get(
        "/api/v1/articles", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200


def test_client_cannot_download_another_clients_report(client, clients_and_reports):
    token = _token(client, "user1@example.com")
    other_report_id = clients_and_reports["Beta"]["report"].id
    response = client.get(
        f"/api/v1/reports/{other_report_id}/download",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403


def test_client_cannot_read_another_clients_narratives(client, clients_and_reports):
    token = _token(client, "user1@example.com")
    other_client_id = clients_and_reports["Beta"]["client"].id
    response = client.get(
        f"/api/v1/narratives?client_id={other_client_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403


def test_client_cannot_read_another_users_notifications(client, clients_and_reports):
    token = _token(client, "user1@example.com")
    response = client.get(
        "/api/v1/notifications/unread?user_email=user2@example.com",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403


def test_client_cannot_generate_country_reports(client, clients_and_reports):
    token = _token(client, "user1@example.com")
    response = client.post(
        "/api/v1/reports/generate",
        json={"country_code": "mk"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403
