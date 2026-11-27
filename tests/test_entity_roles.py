"""Who held which office, and the one thing the source will not tell us.

Wikidata records that somebody held an office far more often than it
records when. An undated statement is a true thing about the office
and useless for a question about a year, and treating it as covering
the year being asked about invents a fact that a client would repeat
in public -- "he was minister there in 2021" -- with our name on it.

So the rule these tests exist for is narrow and absolute: a row with
no start date never answers a dated question. Everything else here is
about not importing a volunteer-edited claim straight into a client's
dossier, and about telling "could not fetch" apart from "there is
nothing".
"""

import datetime
import io
import json
import urllib.error

import pytest

from src.ingestion import wikidata_roles
from src.ingestion.wikidata_roles import (
    RoleStatement,
    WikidataRoleFetcher,
    WikidataUnavailable,
    _date,
    parse,
)
from src.intelligence.offices import (
    held_office_at,
    import_statements,
    office_summary,
    roles_for_entity,
)
from src.models.database import (
    Entity,
    EntityRole,
    EntityStatus,
    EntityType,
    RoleSourceKind,
    create_all_tables,
    get_engine,
    get_session_factory,
)


@pytest.fixture()
def db(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path / 'roles.db'}")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    yield session
    session.close()


def _statement(**overrides) -> RoleStatement:
    values = {
        "person_qid": "Q1",
        "person_name": "Јетон Шаќири",
        "position_qid": "Q2",
        "position_name": "Министер за образование и наука на Македонија",
        "started_on": datetime.date(2022, 1, 16),
        "ended_on": None,
        "statement_id": "Q1$abc",
    }
    values.update(overrides)
    return RoleStatement(**values)


# --- the rule ----------------------------------------------------------

def test_an_undated_office_never_answers_a_dated_question(db):
    """The whole reason this table stores dates separately from the fact."""
    role = EntityRole(
        entity_id=1, role="Министер", role_key="министер",
        source_kind=RoleSourceKind.WIKIDATA, source_url="https://example",
        started_on=None, ended_on=None,
    )
    assert role.is_dated is False
    for year in (1999, 2021, 2026):
        assert role.covers_year(year) is False


def test_a_dated_office_covers_the_years_it_spans():
    role = EntityRole(
        entity_id=1, role="Министер", role_key="министер",
        source_kind=RoleSourceKind.WIKIDATA, source_url="https://example",
        started_on=datetime.datetime(2020, 5, 1),
        ended_on=datetime.datetime(2022, 3, 31),
    )
    assert role.covers_year(2019) is False
    assert role.covers_year(2020) is True
    assert role.covers_year(2021) is True
    assert role.covers_year(2022) is True
    assert role.covers_year(2023) is False


def test_an_office_with_no_end_runs_to_the_present():
    role = EntityRole(
        entity_id=1, role="Министер", role_key="министер",
        source_kind=RoleSourceKind.WIKIDATA, source_url="https://example",
        started_on=datetime.datetime(2022, 1, 16), ended_on=None,
    )
    assert role.covers_year(2021) is False
    assert role.covers_year(2026) is True


# --- reading the source ------------------------------------------------

@pytest.mark.parametrize("value,expected", [
    ("+2016-12-30T00:00:00Z", datetime.date(2016, 12, 30)),
    # Wikidata writes an unknown month or day as zero: "some time in
    # 2021". Raised to the first of the period, never capped -- an
    # earlier version clamped the day to 28 and turned 30 December
    # into the 28th.
    ("2021-00-00T00:00:00Z", datetime.date(2021, 1, 1)),
    ("2020-02-30T00:00:00Z", datetime.date(2020, 1, 1)),
    (None, None),
    ("nonsense", None),
])
def test_wikidata_dates_are_read_without_being_invented(value, expected):
    assert _date(value) == expected


def _payload(**overrides) -> dict:
    row = {
        "person": {"value": "http://www.wikidata.org/entity/Q1"},
        "personLabel": {"value": "Артан Груби"},
        "position": {"value": "http://www.wikidata.org/entity/Q2"},
        "positionLabel": {"value": "пратеник во Собранието"},
        "start": {"value": "2016-12-30T00:00:00Z"},
        "end": {"value": "2020-08-04T00:00:00Z"},
        "statement": {"value": "http://www.wikidata.org/entity/statement/Q1-abc"},
    }
    row.update(overrides)
    return {"results": {"bindings": [row]}}


def test_a_statement_is_read_with_its_dates():
    statement = parse(_payload())[0]

    assert statement.person_name == "Артан Груби"
    assert statement.started_on == datetime.date(2016, 12, 30)
    assert statement.ended_on == datetime.date(2020, 8, 4)
    assert statement.person_url == "https://www.wikidata.org/wiki/Q1"


def test_a_row_with_no_label_is_skipped():
    """A label that is the QID means Wikidata has no name in Macedonian
    or English. "Q12345 was a minister" helps nobody and matches no
    registry entry."""
    assert parse(_payload(personLabel={"value": "Q1"})) == []


def test_a_statement_without_dates_is_still_read():
    payload = _payload()
    payload["results"]["bindings"][0].pop("start")
    payload["results"]["bindings"][0].pop("end")

    statement = parse(payload)[0]

    assert statement.is_dated is False
    assert statement.started_on is None


# --- the refusal -------------------------------------------------------

def _http_error(code: int, body: bytes) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "https://query.wikidata.org/sparql", code, "nope", {}, io.BytesIO(body),
    )


def test_being_rate_limited_is_an_error_not_an_empty_result():
    """"Could not fetch" and "there are no offices" are opposite
    answers, and a caller handed an empty list cannot tell them apart.
    An importer that treats one as the other empties the table."""
    def opener(request, timeout=None):
        raise _http_error(429, b"Aggressively rate-limiting to 1 req / min")

    with pytest.raises(WikidataUnavailable) as caught:
        WikidataRoleFetcher(opener=opener).fetch()

    assert "Nothing was imported" in str(caught.value)
    assert "rate-limiting" in str(caught.value)


def test_an_html_error_page_is_not_printed_at_an_operator():
    def opener(request, timeout=None):
        raise _http_error(429, b"<!DOCTYPE html><html><title>Wikimedia Error</title>")

    with pytest.raises(WikidataUnavailable) as caught:
        WikidataRoleFetcher(opener=opener).fetch()

    assert "<html" not in str(caught.value)
    assert "error page" in str(caught.value)


def test_an_unreachable_service_is_the_same_kind_of_answer():
    def opener(request, timeout=None):
        raise OSError("connection reset")

    with pytest.raises(WikidataUnavailable):
        WikidataRoleFetcher(opener=opener).fetch()


# --- importing ---------------------------------------------------------

def test_a_name_the_registry_does_not_hold_lands_in_the_review_queue(db):
    """Not in the dossier. Wikidata is volunteer-edited, and an
    approved entity is one a client sees."""
    import_statements(db, [_statement()])
    db.flush()

    entity = db.query(Entity).filter(Entity.name == "Јетон Шаќири").one()
    assert entity.status == EntityStatus.NEEDS_REVIEW
    assert entity.metadata_json["wikidata_url"].endswith("/Q1")


def test_a_name_the_registry_holds_is_reused_not_duplicated(db):
    known = Entity(
        name="Јетон Шаќири", canonical_name="јетон шаќири",
        entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
    )
    db.add(known)
    db.flush()

    report = import_statements(db, [_statement()])
    db.flush()

    assert report.entities_matched == 1
    assert report.entities_created == 0
    assert db.query(Entity).count() == 1
    assert db.query(Entity).one().status == EntityStatus.APPROVED


def test_rerunning_updates_the_statement_rather_than_storing_it_twice(db):
    import_statements(db, [_statement(started_on=None)])
    db.flush()
    # Somebody adds the start date upstream.
    report = import_statements(db, [_statement(started_on=datetime.date(2022, 1, 16))])
    db.flush()

    assert report.roles_updated == 1
    role = db.query(EntityRole).one()
    assert role.started_on.date() == datetime.date(2022, 1, 16)


def test_an_institution_is_linked_only_when_its_name_is_in_the_office(db):
    """A fuzzy guess attaches a minister to the wrong ministry, which
    is the kind of claim this table exists to make checkable."""
    assembly = Entity(
        name="Собрание", canonical_name="собрание",
        entity_type=EntityType.ORGANIZATION, status=EntityStatus.APPROVED,
    )
    unrelated = Entity(
        name="Министерство за внатрешни работи",
        canonical_name="министерство за внатрешни работи",
        entity_type=EntityType.ORGANIZATION, status=EntityStatus.APPROVED,
    )
    db.add_all([assembly, unrelated])
    db.flush()

    import_statements(db, [
        _statement(position_name="пратеник во Собранието", statement_id="Q1$a"),
        _statement(position_name="Министер за образование и наука", statement_id="Q1$b"),
    ])
    db.flush()

    linked = {
        role.role: role.institution_entity_id
        for role in db.query(EntityRole).all()
    }
    assert linked["пратеник во Собранието"] == assembly.id
    assert linked["Министер за образование и наука"] is None


def test_an_unapproved_institution_is_not_linked(db):
    """The office table is read out to clients; an unreviewed
    organisation is one nobody has checked."""
    db.add(Entity(
        name="Собрание", canonical_name="собрание",
        entity_type=EntityType.ORGANIZATION, status=EntityStatus.NEEDS_REVIEW,
    ))
    db.flush()

    import_statements(db, [_statement(position_name="пратеник во Собранието")])
    db.flush()

    assert db.query(EntityRole).one().institution_entity_id is None


# --- reading -----------------------------------------------------------

def test_a_year_query_drops_the_undated_rows(db):
    import_statements(db, [
        _statement(statement_id="Q1$dated", started_on=datetime.date(2020, 1, 1),
                   ended_on=datetime.date(2021, 6, 1)),
        _statement(statement_id="Q1$undated", started_on=None, ended_on=None,
                   position_name="Неизвесна функција"),
    ])
    db.flush()
    entity_id = db.query(Entity).one().id

    assert len(roles_for_entity(db, entity_id)) == 2
    assert len(roles_for_entity(db, entity_id, year=2020)) == 1
    assert roles_for_entity(db, entity_id, year=2023) == []


def test_who_held_office_at_an_institution_in_a_year(db):
    """The owner's example: the accuser was himself minister there."""
    assembly = Entity(
        name="Собрание", canonical_name="собрание",
        entity_type=EntityType.ORGANIZATION, status=EntityStatus.APPROVED,
    )
    db.add(assembly)
    db.flush()
    import_statements(db, [
        _statement(person_qid="Q10", person_name="Артан Груби", statement_id="Q10$a",
                   position_name="пратеник во Собранието",
                   started_on=datetime.date(2016, 12, 30),
                   ended_on=datetime.date(2020, 8, 4)),
        _statement(person_qid="Q11", person_name="Друг Пратеник", statement_id="Q11$a",
                   position_name="пратеник во Собранието",
                   started_on=datetime.date(2022, 1, 1), ended_on=None),
    ])
    db.flush()

    in_2018 = held_office_at(db, institution_entity_id=assembly.id, year=2018)
    in_2023 = held_office_at(db, institution_entity_id=assembly.id, year=2023)

    assert [role.entity.name for role in in_2018] == ["Артан Груби"]
    assert [role.entity.name for role in in_2023] == ["Друг Пратеник"]


def test_the_summary_says_how_many_offices_have_no_dates(db):
    """"Three offices on record" and "three offices on record, two of
    them undated" are different statements and only one is true."""
    import_statements(db, [
        _statement(statement_id="Q1$a", started_on=datetime.date(2020, 1, 1)),
        _statement(statement_id="Q1$b", started_on=None, position_name="Друга функција"),
        _statement(statement_id="Q1$c", started_on=None, position_name="Трета функција"),
    ])
    db.flush()
    entity_id = db.query(Entity).one().id

    summary = office_summary(db, entity_id)

    assert summary["roles_held"] == 3
    assert summary["undated"] == 2
    assert "say the office was held and not when" in summary["note"]
