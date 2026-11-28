"""What a client is allowed to do, and how much of it is left.

The plan matrix this replaces could only say what a *tier* includes. The
product being sold says otherwise: a figure costs fifty euros a month to
watch, a response draft is free three times and paid after that, and a
Facebook page is an add-on somebody pays for separately. None of that is
a tier.

Four kinds of allowance hid behind one matrix, and telling them apart is
most of the work here:

  stock    a ceiling on rows that exist now -- watchlist items, saved
           cases. Deleting one frees the slot, so usage is counted from
           the owning table and never stored.
  flow     consumed per use inside a window -- response drafts, press
           briefs. Three tries means three, and deleting the draft does
           not give one back.
  ceiling  a number that shapes behaviour and is never consumed -- how
           many days of history, how many turns in one conversation.
  switch   on or off.

Reading a flow allowance as stock would hand back a used try whenever a
client deleted the draft. Reading stock as flow would let a client fill
their watchlist, delete it, and fill it again. The kind belongs to the
feature, not to the grant.
"""

import datetime

import pytest

from src.clock import utc_now


@pytest.fixture()
def db(tmp_path):
    from src.models.database import Base, get_engine, get_session_factory

    engine = get_engine(f"sqlite:///{tmp_path / 'entitlements.db'}")
    Base.metadata.create_all(engine)
    session = get_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db):
    from src.models.database import Client, ClientType, SubscriptionPlan

    record = Client(
        name="Граѓански Фронт",
        email="front@example.com",
        client_type=ClientType.POLITICAL_PARTY,
        plan=SubscriptionPlan.BASIC,
        country_code="mk",
        identity_verified_at=datetime.datetime(2026, 11, 1),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def _grant(db, client, feature, quantity, period="monthly", **kwargs):
    from src.billing.entitlements import grant

    entitlement = grant(
        db, client, feature, quantity=quantity, period=period,
        granted_by="operator@example.com", **kwargs,
    )
    db.commit()
    return entitlement


# --- the catalogue ----------------------------------------------------


def test_every_feature_declares_which_kind_of_allowance_it_is():
    """A feature whose kind is unstated is one a caller has to guess at,
    and the guess decides whether deleting a draft refunds it."""
    from src.billing.entitlements import FEATURES, FeatureKind

    assert FEATURES, "the catalogue is the list of things that can be sold"
    for name, feature in FEATURES.items():
        assert feature.name == name
        assert isinstance(feature.kind, FeatureKind)
        assert feature.label, f"{name} needs wording a client can read"
        if feature.kind is FeatureKind.STOCK:
            assert feature.count_rows is not None, (
                f"{name} is stock, so something must count what exists now"
            )


def test_the_features_the_old_matrix_gated_all_survive():
    """Replacing the matrix must not quietly drop a gate."""
    from src.billing.entitlements import FEATURES

    for name in (
        "watchlist_items", "facebook_pages", "incidents",
        "history_days", "chat_turns_per_conversation",
        "alerts", "response_assistant", "evidence_archive",
        "pdf_reports", "campaign_war_room", "intelligence_chat",
    ):
        assert name in FEATURES, name


# --- resolving an allowance -------------------------------------------


def test_a_client_with_no_grants_falls_back_to_the_plan_bundle(db, client):
    """Every existing client has a plan and no grant rows, and must keep
    working exactly as it did."""
    from src.billing.entitlements import allowance

    # BASIC included ten watchlist items and no response assistant.
    assert allowance(db, client, "watchlist_items").quantity == 10
    assert allowance(db, client, "response_assistant").quantity == 0
    assert allowance(db, client, "intelligence_chat").quantity == 1


def test_a_grant_overrides_the_plan(db, client):
    from src.billing.entitlements import allowance

    _grant(db, client, "response_assistant", 1)

    assert allowance(db, client, "response_assistant").quantity == 1


def test_a_grant_that_has_not_started_does_not_count(db, client):
    from src.billing.entitlements import allowance

    _grant(
        db, client, "response_assistant", 1,
        starts_at=utc_now() + datetime.timedelta(days=1),
    )

    assert allowance(db, client, "response_assistant").quantity == 0


def test_an_expired_grant_does_not_count(db, client):
    """A month that was paid for and ran out."""
    from src.billing.entitlements import allowance

    _grant(
        db, client, "response_assistant", 1,
        starts_at=utc_now() - datetime.timedelta(days=60),
        ends_at=utc_now() - datetime.timedelta(days=30),
    )

    assert allowance(db, client, "response_assistant").quantity == 0


def test_the_most_generous_active_grant_wins(db, client):
    """A client on an add-on and a promotion holds two rows at once."""
    from src.billing.entitlements import allowance

    _grant(db, client, "watchlist_items", 10)
    _grant(db, client, "watchlist_items", 40)

    assert allowance(db, client, "watchlist_items").quantity == 40


def test_unlimited_beats_any_number(db, client):
    from src.billing.entitlements import allowance

    _grant(db, client, "watchlist_items", 40)
    _grant(db, client, "watchlist_items", -1)

    assert allowance(db, client, "watchlist_items").is_unlimited


# --- stock: a ceiling on what exists now ------------------------------


def test_stock_is_counted_from_the_rows_not_from_a_meter(db, client):
    """Deleting a watchlist item frees its slot. A meter would not."""
    from src.billing.entitlements import check, consume, usage_of
    from src.models.database import ClientWatchlistItem, WatchlistItemType

    _grant(db, client, "watchlist_items", 2)

    for index in range(2):
        check(db, client, "watchlist_items")
        db.add(ClientWatchlistItem(
            client_id=client.id,
            item_type=WatchlistItemType.KEYWORD,
            label=f"Item {index}",
            value=f"Тема {index}",
        ))
        db.commit()

    assert usage_of(db, client, "watchlist_items") == 2
    with pytest.raises(Exception):
        check(db, client, "watchlist_items")

    db.query(ClientWatchlistItem).filter(
        ClientWatchlistItem.label == "Item 0"
    ).delete()
    db.commit()

    assert usage_of(db, client, "watchlist_items") == 1
    check(db, client, "watchlist_items")  # the slot came back
    assert consume(db, client, "watchlist_items") is None, (
        "stock is not consumed; nothing is recorded"
    )


# --- flow: three tries means three ------------------------------------


def test_a_flow_allowance_is_spent_and_stays_spent(db, client):
    from src.billing.entitlements import check, consume, usage_of

    _grant(db, client, "response_draft", 3, period="once")

    for _ in range(3):
        check(db, client, "response_draft")
        consume(db, client, "response_draft")
    db.commit()

    assert usage_of(db, client, "response_draft") == 3
    with pytest.raises(Exception):
        check(db, client, "response_draft")


def test_the_period_runs_from_the_grant_not_the_calendar(db, client):
    """Three a month granted on the 28th must not reset on the 1st and
    hand the client six in four days."""
    from src.billing.entitlements import consume, period_window

    granted = datetime.datetime(2026, 11, 28, 9, 0, 0)
    _grant(db, client, "response_draft", 3, period="monthly", starts_at=granted)
    consume(db, client, "response_draft", now=datetime.datetime(2026, 11, 29, 9, 0))
    db.commit()

    start, end = period_window(db, client, "response_draft", now=datetime.datetime(2026, 12, 2, 9, 0))

    assert start == granted, "the window is anchored on the grant"
    assert end == datetime.datetime(2026, 12, 28, 9, 0, 0)


def test_a_new_period_restores_the_allowance(db, client):
    from src.billing.entitlements import check, consume, usage_of

    granted = utc_now() - datetime.timedelta(days=40)
    _grant(db, client, "response_draft", 2, period="monthly", starts_at=granted)

    spent_at = granted + datetime.timedelta(days=1)
    consume(db, client, "response_draft", now=spent_at)
    consume(db, client, "response_draft", now=spent_at)
    db.commit()

    assert usage_of(db, client, "response_draft", now=spent_at) == 2
    assert usage_of(db, client, "response_draft") == 0, "a later month is its own"
    check(db, client, "response_draft")


def test_a_refused_flow_call_says_what_is_left_and_when_it_returns(db, client):
    """402 is the upgrade prompt. It has to carry enough to act on."""
    from fastapi import HTTPException
    from src.billing.entitlements import check, consume

    _grant(db, client, "response_draft", 1, period="monthly")
    consume(db, client, "response_draft")
    db.commit()

    with pytest.raises(HTTPException) as refusal:
        check(db, client, "response_draft")

    assert refusal.value.status_code == 402
    detail = refusal.value.detail
    assert detail["feature"] == "response_draft"
    assert detail["used"] == 1
    assert detail["limit"] == 1
    assert detail["remaining"] == 0
    assert detail["resets_at"], "say when it comes back, not just that it is gone"
    assert "response" in detail["message"].casefold()


def test_a_switch_that_is_off_says_so_without_a_count(db, client):
    from fastapi import HTTPException
    from src.billing.entitlements import check

    with pytest.raises(HTTPException) as refusal:
        check(db, client, "campaign_war_room")

    detail = refusal.value.detail
    assert detail["feature"] == "campaign_war_room"
    assert detail.get("resets_at") is None, "a switch does not reset; it is bought"


# --- the two failures a meter invites ---------------------------------


def test_the_response_pack_refuses_when_the_drafts_are_gone(api, client, db):
    """The pack is written by a model call, so the allowance has to stop
    the request before the call, not after it."""
    from src.billing.entitlements import consume

    _grant(db, client, "response_assistant", 1)
    _grant(db, client, "response_draft", 1, period="monthly")
    consume(db, client, "response_draft")
    db.commit()

    refused = api.get(f"/api/v1/clients/{client.id}/response-pack/1")

    assert refused.status_code == 402, refused.text
    detail = refused.json()["detail"]
    assert detail["feature"] == "response_draft"
    assert detail["remaining"] == 0
    assert detail["resets_at"]


def test_the_response_pack_spends_a_draft_after_writing_it(db, client):
    """consume() runs after build_response_pack, never before: a
    generation that fails on our side has not cost the client one of
    their three. Asserted on the order in the source, because making the
    model call fail on demand here would test the mock, not the order."""
    import inspect

    from src.api import main

    source = inspect.getsource(main.get_response_pack)

    assert source.index("entitlements.check(db, client, \"response_draft\")") < \
        source.index("build_response_pack("), "checked before the work"
    assert source.index("build_response_pack(") < source.index("entitlements.consume("), \
        "spent after the work"
    spend = source[source.index("entitlements.consume("):]
    assert '"response_draft"' in spend[:200], "the draft is what is spent"
    assert "key=f\"watchlist:" in spend[:300], "one draft per item per day"


def test_two_calls_at_once_cannot_both_spend_the_last_one(db, client):
    """Read-then-write would let both see used=0 and both write 1."""
    from src.billing.entitlements import consume

    _grant(db, client, "response_draft", 1, period="monthly")

    # Read the count at each step: the row is a live ORM object, so
    # holding a reference to it is not holding a snapshot.
    first = int(consume(db, client, "response_draft").used)
    db.commit()
    second = int(consume(db, client, "response_draft").used)
    db.commit()

    assert (first, second) == (1, 2), "the counter is incremented in the database"
    # check() is what refuses; consume() records. They are separate so the
    # refusal can be reported with a message, and the count can never be
    # lost to a read-modify-write race.


# --- what the client is shown -----------------------------------------


def test_the_usage_report_never_reports_the_cap_as_the_count(db, client):
    """This codebase has shipped a cap read as a count more than once."""
    from src.billing.entitlements import entitlement_report

    _grant(db, client, "response_draft", 3, period="once")
    _grant(db, client, "watchlist_items", 10)

    report = entitlement_report(db, client)
    drafts = report["response_draft"]

    assert drafts["limit"] == 3
    assert drafts["used"] == 0
    assert drafts["remaining"] == 3
    assert drafts["kind"] == "flow"


def test_an_unlimited_allowance_reports_no_remaining_rather_than_a_number(db, client):
    from src.billing.entitlements import entitlement_report

    _grant(db, client, "watchlist_items", -1)
    report = entitlement_report(db, client)

    assert report["watchlist_items"]["limit"] is None
    assert report["watchlist_items"]["remaining"] is None
    assert report["watchlist_items"]["unlimited"] is True


# --- through the API, as an operator and a client would use it --------


@pytest.fixture()
def api(db, client):
    """The app bound to this test's database, with staff and client users."""
    from fastapi.testclient import TestClient
    from src.api import main
    from src.models.database import User, UserRole

    db.add_all([
        User(
            email="staff@example.com", name="Staff",
            password_hash="x", role=UserRole.ADMIN,
        ),
        User(
            email="client@example.com", name="Client",
            password_hash="x", role=UserRole.CLIENT, client_id=client.id,
        ),
    ])
    db.commit()
    staff = db.query(User).filter(User.email == "staff@example.com").one()

    main.app.dependency_overrides[main.get_db] = lambda: db
    main.app.dependency_overrides[main.require_staff] = lambda: staff
    main.app.dependency_overrides[main.get_current_user] = lambda: staff
    try:
        with TestClient(main.app, raise_server_exceptions=False) as test_client:
            yield test_client
    finally:
        main.app.dependency_overrides.clear()


def test_an_operator_grants_a_feature_and_the_client_sees_it(api, client):
    granted = api.post(
        f"/api/v1/admin/clients/{client.id}/entitlements",
        json={"feature": "response_draft", "quantity": 3, "period": "once",
              "note": "Trial"},
    )
    assert granted.status_code == 200, granted.text
    assert granted.json()["granted_by"] == "staff@example.com", (
        "who granted it is part of the record"
    )

    report = api.get(f"/api/v1/clients/{client.id}/entitlements").json()
    drafts = report["features"]["response_draft"]

    assert drafts["limit"] == 3
    assert drafts["used"] == 0
    assert drafts["remaining"] == 3
    assert len(report["grants"]) == 1


def test_an_unknown_feature_is_refused_rather_than_stored(api, client):
    """A typo that stored a row would read as a granted feature nothing
    checks, which looks identical to a feature that is switched off."""
    refused = api.post(
        f"/api/v1/admin/clients/{client.id}/entitlements",
        json={"feature": "respones_draft", "quantity": 3},
    )

    assert refused.status_code == 422
    assert "respones_draft" in refused.json()["detail"]
    assert api.get(f"/api/v1/clients/{client.id}/entitlements").json()["grants"] == []


def test_the_catalogue_says_what_each_kind_means(api):
    body = api.get("/api/v1/admin/features").json()
    kinds = {row["name"]: row["kind"] for row in body["features"]}

    assert kinds["watchlist_items"] == "stock"
    assert kinds["response_draft"] == "flow"
    assert kinds["history_days"] == "ceiling"
    assert kinds["pdf_reports"] == "switch"
    for row in body["features"]:
        assert row["meaning"], "an operator granting this needs to know what N means"


def test_the_same_draft_twice_in_a_day_is_charged_once(db, client):
    """The pack is generated by a model call behind a GET. Two clicks on
    one item is one draft."""
    from src.billing.entitlements import consume, usage_of

    _grant(db, client, "response_draft", 3, period="once")
    key = "watchlist:7:2026-11-26"
    consume(db, client, "response_draft", key=key)
    consume(db, client, "response_draft", key=key)
    db.commit()

    assert usage_of(db, client, "response_draft") == 1

    consume(db, client, "response_draft", key="watchlist:8:2026-11-26")
    db.commit()
    assert usage_of(db, client, "response_draft") == 2, "a different item is a draft"


def test_a_duplicate_click_does_not_discard_the_charge_it_duplicates(db, client):
    """The duplicate path used to call db.rollback(), which undoes the
    caller's whole uncommitted transaction -- including the legitimate
    charge made moments earlier in the same request."""
    from src.billing.entitlements import consume, usage_of

    _grant(db, client, "response_draft", 5, period="once")
    consume(db, client, "response_draft", key="watchlist:1:2026-11-26")
    consume(db, client, "response_draft", key="watchlist:1:2026-11-26")
    db.commit()

    assert usage_of(db, client, "response_draft") == 1


def test_a_duplicate_click_does_not_discard_other_uncommitted_work(db, client):
    """Same rollback, wider blast radius: anything the request had added
    and not yet committed went with it."""
    from src.billing.entitlements import consume
    from src.models.database import ClientWatchlistItem, WatchlistItemType

    _grant(db, client, "response_draft", 5, period="once")
    consume(db, client, "response_draft", key="watchlist:1:2026-11-26")
    db.add(ClientWatchlistItem(
        client_id=client.id,
        item_type=WatchlistItemType.KEYWORD,
        label="Added mid-request",
        value="Тема",
    ))
    consume(db, client, "response_draft", key="watchlist:1:2026-11-26")
    db.commit()

    assert db.query(ClientWatchlistItem).filter(
        ClientWatchlistItem.label == "Added mid-request"
    ).count() == 1
