"""Legal context follows the accusation, not the client's name.

A legal document never contains "Izet Mexhiti". Looking one up by the client's
label returned the same three generic cards whatever the person was accused
of, so these tests pin the signal to the detected attack categories.
"""

import datetime

import pytest

from src.intelligence.response_pack import build_response_pack
from src.clock import utc_now
from src.intelligence.legal_context import (
    _ALLEGATION_LEGAL_PROFILES,
    _allegation_legal_terms,
    allegation_research_notes,
    macedonian_legal_context,
)
from src.models.database import (
    Client,
    ClientType,
    ClientWatchlistItem,
    LegalDocument,
    LegalSourceStatus,
    SubscriptionPlan,
    WatchlistItemType,
    create_all_tables,
    get_engine,
    get_session_factory,
)
from src.processing.attack_analysis import CATEGORY_TERMS


@pytest.fixture
def db(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path / 'legal.db'}")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()


def _areas(context: list[dict]) -> list[str]:
    return [card["area"] for card in context]


def test_every_detected_category_has_a_legal_profile():
    """A category with no profile would silently fall back to generic cards."""
    assert set(CATEGORY_TERMS) == set(_ALLEGATION_LEGAL_PROFILES)


def test_allegation_terms_cover_all_three_languages():
    """The search is truncated, so each profile's first terms must not be
    all-English -- the stored corpus is mostly Macedonian."""
    for category, profile in _ALLEGATION_LEGAL_PROFILES.items():
        leading = profile["terms"][:6]
        assert any(any("Ѐ" <= ch <= "ӿ" for ch in term) for term in leading), category
        assert any(term.isascii() for term in leading), category


def test_no_categories_keeps_the_generic_cards(db):
    context = macedonian_legal_context(db, "mk", "Izet Mexhiti", None)

    assert _areas(context) == [
        "Freedom of expression and public debate",
        "Defamation and insult risk",
        "Presumption of innocence",
    ]


def test_corruption_allegation_leads_with_the_corruption_card(db):
    context = macedonian_legal_context(
        db, "mk", "Izet Mexhiti", None, allegation_categories=["corruption"]
    )

    assert _areas(context)[0] == "Corruption and abuse of office allegations"
    assert "Freedom of expression and public debate" in _areas(context)


def test_each_detected_category_contributes_a_card(db):
    context = macedonian_legal_context(
        db,
        "mk",
        "Izet Mexhiti",
        None,
        allegation_categories=["personal_attack", "crime_legal"],
    )

    assert _areas(context)[:2] == [
        "Defamation, insult, and personal reputation",
        "Criminal allegations and active proceedings",
    ]


def test_repeated_and_unknown_categories_are_ignored(db):
    context = macedonian_legal_context(
        db,
        "mk",
        "Izet Mexhiti",
        None,
        allegation_categories=["corruption", "corruption", "not_a_category"],
    )

    assert _areas(context).count("Corruption and abuse of office allegations") == 1
    assert len(context) == 4


def test_stored_document_is_found_by_the_allegation_not_the_name(db):
    """The bug this change fixes: the name matched nothing, so a stored law
    that applied to the accusation was never shown."""
    db.add(LegalDocument(
        title="Law on Prevention of Corruption and Conflict of Interest",
        country_code="mk",
        legal_area="Anti-corruption",
        summary="Obligations of public officials in procurement.",
        source_status=LegalSourceStatus.OFFICIAL,
        confidence_score=0.9,
    ))
    db.commit()

    by_name = macedonian_legal_context(db, "mk", "Izet Mexhiti", None)
    by_allegation = macedonian_legal_context(
        db, "mk", "Izet Mexhiti", None, allegation_categories=["corruption"]
    )

    assert "Anti-corruption" not in _areas(by_name)
    assert _areas(by_allegation) == ["Anti-corruption"]


def test_macedonian_document_is_found_by_the_macedonian_term(db):
    db.add(LegalDocument(
        title="Закон за спречување корупција",
        country_code="mk",
        legal_area="Антикорупција",
        source_status=LegalSourceStatus.OFFICIAL,
        confidence_score=0.9,
    ))
    db.commit()

    context = macedonian_legal_context(
        db, "mk", "Izet Mexhiti", None, allegation_categories=["corruption"]
    )

    assert _areas(context) == ["Антикорупција"]


def test_another_country_is_not_searched(db):
    db.add(LegalDocument(
        title="Law on Prevention of Corruption",
        country_code="al",
        legal_area="Anti-corruption",
        source_status=LegalSourceStatus.OFFICIAL,
    ))
    db.commit()

    context = macedonian_legal_context(
        db, "mk", "Izet Mexhiti", None, allegation_categories=["corruption"]
    )

    assert "Anti-corruption" not in _areas(context)


def test_election_rules_surface_from_the_allegation_text(db):
    risk_item = {
        "attack_details": [
            {"allegation": "The opposition accused him of misusing the campaign budget."}
        ]
    }

    context = macedonian_legal_context(
        db,
        "mk",
        "Izet Mexhiti",
        allegation_research_notes(risk_item, None),
        allegation_categories=["corruption"],
    )

    assert "Election and campaign communications" in _areas(context)


def test_allegation_research_notes_joins_notes_and_allegations():
    risk_item = {
        "attack_details": [
            {"allegation": "Accused of rigging a tender."},
            {"allegation": None},
            {"title": "no allegation key"},
        ]
    }

    assert allegation_research_notes(risk_item, "Watch the ministry") == (
        "Watch the ministry Accused of rigging a tender."
    )


def test_allegation_research_notes_caps_the_sentences():
    risk_item = {"attack_details": [{"allegation": f"claim {index}"} for index in range(9)]}

    notes = allegation_research_notes(risk_item, None)

    assert notes.split(" claim ")[1:] == ["1", "2", "3", "4"]


def test_allegation_research_notes_is_none_when_there_is_nothing():
    assert allegation_research_notes({}, None) is None
    assert allegation_research_notes({"attack_details": []}, "") is None


def test_allegation_legal_terms_are_empty_without_categories():
    assert _allegation_legal_terms([]) == []


def test_response_pack_passes_the_allegation_through(db):
    """The wiring, not just the lookup: a pack built for a corruption attack
    must carry the corruption card."""
    since = utc_now() - datetime.timedelta(days=30)
    client = Client(
        name="Figure",
        email="figure@example.com",
        client_type=ClientType.POLITICAL_FIGURE,
        plan=SubscriptionPlan.PRO,
        country_code="mk",
    )
    db.add(client)
    db.flush()
    item = ClientWatchlistItem(
        client_id=client.id,
        item_type=WatchlistItemType.ENTITY,
        label="Izet Mexhiti",
        value="Izet Mexhiti",
    )
    db.add(item)
    db.commit()

    pack = build_response_pack(
        db,
        client,
        item,
        {
            "severity": "high",
            "attack_categories": {"corruption": 2},
            "attack_details": [{"allegation": "Accused of rigging a tender."}],
        },
        [],
        since,
    )

    assert _areas(pack["legal_context"])[0] == "Corruption and abuse of office allegations"
