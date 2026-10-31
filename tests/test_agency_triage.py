"""An agency opens one screen and learns which account needs them."""

import datetime

import pytest

from src.clock import utc_now
from src.intelligence.triage import (
    _movement,
    _status,
    build_agency_triage,
    runs_an_agency_desk,
)
from src.models.database import (
    Article,
    Client,
    ClientType,
    ClientWatchlistItem,
    Source,
    SubscriptionPlan,
    WatchlistItemType,
    create_all_tables,
    get_engine,
    get_session_factory,
)

NOW = utc_now()
DAYS = 7
SINCE = NOW - datetime.timedelta(days=DAYS)


@pytest.fixture
def db(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path / 'triage.db'}")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def source(db):
    record = Source(name="Telma", url="https://telma.example", country_code="mk", language="mk")
    db.add(record)
    db.commit()
    return record


def add_item(db, label):
    item = ClientWatchlistItem(
        client_id=1,
        item_type=WatchlistItemType.KEYWORD,
        label=label,
        value=label,
    )
    db.add(item)
    db.commit()
    return item


def add_article(db, source, label, days_ago):
    when = NOW - datetime.timedelta(days=days_ago)
    article = Article(
        source_id=source.id,
        url=f"https://news.example/{label}/{days_ago}",
        title=f"{label} in the news",
        content=label,
        search_text=label,
        published_at=when,
        fetched_at=when,
        ingested_at=when,
        content_hash=f"{label}-{days_ago}",
    )
    db.add(article)
    db.commit()
    return article


def risk(label, **overrides):
    base = {
        "label": label,
        "severity": "medium",
        "article_count": 3,
        "source_count": 2,
        "attack_count": 0,
        "attack_categories": {},
        "attack_details": [],
        # The newest matched story, whatever its tone. The desk used to
        # read its headline out of the attack list, so every account
        # with nothing hostile said about it went out headline-less.
        "latest_title": None,
        "latest_source": None,
    }
    base.update(overrides)
    return base


def test_only_agencies_get_the_desk():
    def client(client_type):
        return Client(name="x", email="x@example.com", client_type=client_type,
                      plan=SubscriptionPlan.PRO, country_code="mk")

    assert runs_an_agency_desk(client(ClientType.PR_AGENCY))
    assert not runs_an_agency_desk(client(ClientType.POLITICAL_FIGURE))
    assert not runs_an_agency_desk(client(ClientType.DIASPORA))


@pytest.mark.parametrize("current,previous,expected", [
    (4, 0, "new"),
    (6, 3, "rising"),
    (9, 2, "rising"),
    (4, 3, "steady"),
    (3, 4, "steady"),
    (2, 8, "fading"),
])
def test_movement_reads_the_two_windows(current, previous, expected):
    assert _movement(current, previous)[0] == expected


def test_movement_says_the_counts_out_loud():
    assert _movement(9, 2)[1] == "9, up from 2."
    assert _movement(4, 0)[1] == "4 new, nothing in the window before."
    assert _movement(2, 8)[1] == "2, down from 8."


@pytest.mark.parametrize("movement,severity,attacks,expected", [
    ("new", "low", 1, "needs_attention"),
    ("rising", "low", 2, "needs_attention"),
    ("steady", "high", 0, "needs_attention"),
    ("fading", "high", 0, "monitor"),
    ("fading", "low", 0, "quiet"),
    ("steady", "medium", 0, "monitor"),
])
def test_status_is_about_today_not_total_size(movement, severity, attacks, expected):
    assert _status(movement, severity, attacks) == expected


def test_a_fading_high_severity_item_stops_shouting():
    """The complaint this fixes: last week's story stayed top of the list."""
    assert _status("fading", "critical", 0) == "monitor"


def test_a_new_story_outranks_a_bigger_old_one(db, source):
    """Ordering is the whole feature. Two articles that broke today beat
    twenty the agency has been handling all week."""
    fresh = add_item(db, "Fresh Account")
    old = add_item(db, "Old Account")
    for day in range(2):
        add_article(db, source, "Fresh Account", day)
    for day in range(8, 16):
        add_article(db, source, "Old Account", day)
    for day in range(3):
        add_article(db, source, "Old Account", day)

    triage = build_agency_triage(
        db,
        [fresh, old],
        [
            risk("Old Account", severity="high", article_count=3, attack_count=1),
            risk("Fresh Account", severity="low", article_count=2, attack_count=1),
        ],
        SINCE,
        DAYS,
    )

    assert [desk["label"] for desk in triage["desks"]] == ["Fresh Account", "Old Account"]
    assert triage["desks"][0]["movement"] == "new"
    assert triage["desks"][1]["movement"] == "fading"


def test_the_previous_window_is_counted_from_the_database(db, source):
    item = add_item(db, "Account")
    for day in (1, 2):
        add_article(db, source, "Account", day)
    for day in (9, 10, 11):
        add_article(db, source, "Account", day)

    triage = build_agency_triage(
        db, [item], [risk("Account", article_count=2)], SINCE, DAYS
    )

    assert triage["desks"][0]["previous_article_count"] == 3
    assert triage["desks"][0]["movement"] == "steady"


def test_the_headline_names_the_account_to_open_first(db, source):
    item = add_item(db, "Account")
    add_article(db, source, "Account", 1)

    triage = build_agency_triage(
        db, [item], [risk("Account", severity="critical", attack_count=2)], SINCE, DAYS
    )

    assert triage["headline"] == "Account needs attention in the last 7 days."
    assert triage["needs_attention"] == 1


def test_a_calm_morning_says_so(db, source):
    item = add_item(db, "Account")
    for day in (1, 9, 10):
        add_article(db, source, "Account", day)

    triage = build_agency_triage(
        db, [item], [risk("Account", severity="low", article_count=1)], SINCE, DAYS
    )

    assert "none needing a response" in triage["headline"]
    assert triage["needs_attention"] == 0


def test_no_coverage_at_all_is_not_an_error(db):
    item = add_item(db, "Account")

    triage = build_agency_triage(db, [item], [], SINCE, DAYS)

    assert triage["desks"] == []
    assert triage["accounts_tracked"] == 1
    assert triage["accounts_with_coverage"] == 0
    assert "No matched coverage" in triage["headline"]


def test_the_update_is_flat_reporting_the_agency_can_paste(db, source):
    item = add_item(db, "Mayor Osmani")
    add_article(db, source, "Mayor Osmani", 1)

    triage = build_agency_triage(
        db,
        [item],
        [risk(
            "Mayor Osmani",
            article_count=5,
            source_count=3,
            attack_count=2,
            attack_categories={"corruption": 2},
            attack_details=[{"title": "Tender questions raised", "reported_by": "Telma"}],
            latest_title="Tender questions raised",
            latest_source="Telma",
        )],
        SINCE,
        DAYS,
    )
    text = triage["desks"][0]["what_to_send"]

    assert "Mayor Osmani: 5 items over the last 7 days across 3 outlets." in text
    assert "2 of them carry attack language (corruption)." in text
    assert "Most recent: Tender questions raised (Telma)." in text
    assert "Open the response pack before replying publicly." in text


def test_the_update_claims_no_attacks_when_there_are_none(db, source):
    item = add_item(db, "Quiet Account")
    add_article(db, source, "Quiet Account", 1)

    triage = build_agency_triage(
        db, [item], [risk("Quiet Account", attack_count=0)], SINCE, DAYS
    )

    assert "attack language" not in triage["desks"][0]["what_to_send"]


def test_the_note_explains_what_movement_is_measured_against(db):
    triage = build_agency_triage(db, [], [], SINCE, DAYS)

    assert "compares this window against the 7 days before it" in triage["note"]


def test_a_risk_item_for_an_unknown_label_is_skipped(db):
    """Risk items and the watchlist are built separately; a mismatch must
    not invent an account."""
    item = add_item(db, "Known")

    triage = build_agency_triage(db, [item], [risk("Vanished")], SINCE, DAYS)

    assert triage["desks"] == []


class TestThroughTheEndpoint:
    @pytest.fixture(scope="class")
    def api(self, tmp_path_factory):
        from fastapi.testclient import TestClient
        from config import settings
        from src.api import main

        url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'triage_api.db'}"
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
                ("agency", ClientType.PR_AGENCY),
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
            f"/api/v1/clients/{client_id}/triage?days=7",
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        )

    def test_an_agency_gets_the_desk(self, api, accounts):
        response = self._get(api, "agency", accounts["agency"])

        assert response.status_code == 200, response.text
        assert response.json()["headline"]
        assert response.json()["window_days"] == 7

    def test_a_single_account_client_is_told_it_does_not_apply(self, api, accounts):
        response = self._get(api, "figure", accounts["figure"])

        assert response.status_code == 400
        assert "several names" in response.json()["detail"]

    def test_the_desk_needs_a_token(self, api, accounts):
        assert api.get(f"/api/v1/clients/{accounts['agency']}/triage").status_code in (401, 403)
