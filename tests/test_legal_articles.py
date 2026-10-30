"""Quoting the law, not concluding it applies.

"The Criminal Code is relevant" is not usable in public. "Article
353(1) says <exact words>" is, and the difference is whether the text
is stored at the granularity a lawyer and a journalist both work in.

The dangerous version of this feature is the one that reads out a
repealed article as current, or presents a keyword match as a legal
finding. These tests pin both lines.
"""

import datetime

import pytest

from src.intelligence.legal_articles import (
    article_citation,
    find_articles,
    legal_reading,
)
from src.models.database import (
    LegalArticle,
    LegalDocument,
    LegalSourceStatus,
    create_all_tables,
    get_engine,
    get_session_factory,
)

NOW = datetime.datetime(2026, 10, 30)


@pytest.fixture
def db(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path / 'legal.db'}")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def code(db):
    document = LegalDocument(
        title="Criminal Code of North Macedonia",
        country_code="mk", legal_area="Criminal law",
        source_status=LegalSourceStatus.OFFICIAL,
    )
    db.add(document)
    db.flush()
    return document


def article(db, code, number, text, **overrides):
    from src.search.normalization import search_blob

    row = LegalArticle(
        legal_document_id=code.id,
        article_number=number,
        heading=overrides.pop("heading", f"Article {number}"),
        text=text,
        language=overrides.pop("language", "mk"),
        search_text=search_blob(text, overrides.pop("heading_text", "")),
        **overrides,
    )
    db.add(row)
    db.commit()
    return row


def test_an_article_is_found_by_the_language_it_uses(db, code):
    article(db, code, "353", "Злоупотреба на службена положба и корупција.")

    found = find_articles(db, ["корупција"], at=NOW)

    assert [row.article_number for row in found] == ["353"]


def test_a_latin_query_reaches_a_cyrillic_statute(db, code):
    """The same normalizer the rest of search uses."""
    article(db, code, "353", "Злоупотреба на службена положба и корупција.")

    assert find_articles(db, ["korupcija"], at=NOW)


def test_a_repealed_article_is_never_returned(db, code):
    """Reading out a repealed article as current is confidently wrong in
    public, which is worse than saying nothing."""
    article(
        db, code, "100", "Стар член за корупција.",
        in_force_from=datetime.datetime(1996, 1, 1),
        in_force_to=datetime.datetime(2020, 1, 1),
    )

    assert find_articles(db, ["корупција"], at=NOW) == []


def test_an_article_not_yet_in_force_is_not_returned_either(db, code):
    article(
        db, code, "400", "Иден член за корупција.",
        in_force_from=datetime.datetime(2030, 1, 1),
    )

    assert find_articles(db, ["корупција"], at=NOW) == []


def test_a_repealed_article_is_returned_for_the_date_it_covered(db, code):
    """Precedent is about the past, so the law as it stood then is the
    relevant text."""
    article(
        db, code, "100", "Стар член за корупција.",
        in_force_from=datetime.datetime(1996, 1, 1),
        in_force_to=datetime.datetime(2020, 1, 1),
    )

    found = find_articles(db, ["корупција"], at=datetime.datetime(2015, 6, 1))

    assert [row.article_number for row in found] == ["100"]


def test_counsel_reviewed_articles_come_first(db, code):
    article(db, code, "900", "Корупција, непрегледано.")
    article(
        db, code, "353", "Корупција, прегледано.",
        source_status=LegalSourceStatus.LAWYER_VERIFIED,
    )

    found = find_articles(db, ["корупција"], at=NOW)

    assert found[0].article_number == "353"


def test_a_citation_quotes_the_article_rather_than_summarising_it(db, code):
    row = article(
        db, code, "353", "Злоупотреба на службена положба и корупција.",
        official_reference="Службен весник 37/1996",
        source_status=LegalSourceStatus.LAWYER_VERIFIED,
    )

    citation = article_citation(row, at=NOW)

    assert citation["text"] == "Злоупотреба на службена положба и корупција."
    assert citation["article_number"] == "353"
    assert citation["law"] == "Criminal Code of North Macedonia"
    assert citation["official_reference"] == "Службен весник 37/1996"
    assert citation["counsel_reviewed"] is True
    assert citation["current"] is True


def test_an_unreviewed_article_says_it_is_for_briefing_a_lawyer(db, code):
    row = article(db, code, "353", "Корупција.")

    citation = article_citation(row, at=NOW)

    assert citation["counsel_reviewed"] is False
    assert "not as a public legal position" in citation["safe_use"]


def test_a_reviewed_article_still_refuses_to_say_it_applies(db, code):
    """The line this feature must not cross: counsel confirming the text
    is not counsel confirming it covers the conduct."""
    row = article(
        db, code, "353", "Корупција.",
        source_status=LegalSourceStatus.LAWYER_VERIFIED,
    )

    assert "still a legal conclusion" in article_citation(row, at=NOW)["safe_use"]


def test_the_reading_states_what_it_is_and_is_not(db, code):
    row = article(db, code, "353", "Корупција.")
    reading = legal_reading([article_citation(row, at=NOW)], "corruption")

    assert reading["has_text"] is True
    assert "corruption language" in reading["headline"]
    assert "not a finding that the law covers what was reported" in reading["detail"]


def test_no_matching_article_says_so_rather_than_reaching(db, code):
    reading = legal_reading([], "corruption")

    assert reading["has_text"] is False
    assert "no text to quote" in reading["detail"]
    assert reading["articles"] == []


def test_the_reading_counts_how_much_is_counsel_reviewed(db, code):
    reviewed = article(
        db, code, "353", "Корупција.", source_status=LegalSourceStatus.LAWYER_VERIFIED,
    )
    unreviewed = article(db, code, "354", "Поткуп.")

    reading = legal_reading(
        [article_citation(reviewed, at=NOW), article_citation(unreviewed, at=NOW)],
        "corruption",
    )

    assert "1 counsel-reviewed" in reading["headline"]


def test_nothing_matches_a_short_or_empty_term(db, code):
    """A two-letter term would match most of a statute book."""
    article(db, code, "353", "Корупција.")

    assert find_articles(db, ["на"], at=NOW) == []
    assert find_articles(db, [], at=NOW) == []


def test_one_allegation_does_not_spend_the_whole_term_budget():
    """A story alleging both a personal attack and corruption searched
    only for "liar" and "traitor" and found nothing -- the first
    category consumed the cap. Terms interleave across categories now."""
    from src.intelligence.response_pack import _article_search_terms

    terms = _article_search_terms({
        "personal_attack": 1, "corruption": 3, "ethics_nepotism": 2,
    })

    assert terms[:3] == ["liar", "corruption", "nepotism"], terms[:3]


def test_a_multi_allegation_story_still_reaches_the_corruption_article(db, code):
    from src.intelligence.response_pack import _article_search_terms

    article(db, code, "353", "Злоупотреба на службена положба и корупција.")
    terms = _article_search_terms({
        "personal_attack": 1, "corruption": 3, "ethics_nepotism": 2, "competence": 1,
    })

    assert [row.article_number for row in find_articles(db, terms, at=NOW)] == ["353"]


def test_the_reading_does_not_attribute_a_match_to_one_allegation(db, code):
    """It said "the personal attack language" about an article found on
    corruption terms, because it named whichever category came first.
    Retrieval searches all of them at once."""
    from src.intelligence.legal_articles import allegation_label

    assert allegation_label({"corruption": 3}) == "corruption"
    assert allegation_label({"personal_attack": 1, "corruption": 3}) is None

    row = article(db, code, "353", "Корупција.")
    reading = legal_reading([article_citation(row, at=NOW)], None)

    assert "the allegation language in this coverage" in reading["headline"]


def test_text_with_amendments_after_it_warns_loudest(db, code):
    """Fluent, confident and out of date is the worst failure available
    here -- louder than not having counsel's sign-off."""
    row = article(
        db, code, "353", "Корупција.",
        text_version="original", later_amendments=4,
        in_force_from=datetime.datetime(1996, 1, 1),
        source_status=LegalSourceStatus.LAWYER_VERIFIED,
    )

    citation = article_citation(row, at=NOW)

    assert citation["reflects_amendments"] is False
    assert "Text as first enacted from 1996-01-01" in citation["safe_use"]
    assert "4 amending act(s) came after it" in citation["safe_use"]


def test_a_consolidation_nothing_has_amended_is_not_warned_about(db, code):
    """later_amendments counts only acts that postdate the text, so zero
    means this consolidation is still current."""
    row = article(db, code, "353", "Корупција.", text_version="consolidated", later_amendments=0)

    assert article_citation(row, at=NOW)["reflects_amendments"] is True


def test_a_superseded_consolidation_warns_too(db, code):
    """The hole found on real data: a 2012 consolidation with a 2015
    amendment behind it is as out of date as any original, and showed
    no warning because the check keyed on version rather than dates."""
    row = article(
        db, code, "353", "Корупција.", text_version="consolidated",
        later_amendments=2, in_force_from=datetime.datetime(2012, 1, 1),
    )

    citation = article_citation(row, at=NOW)

    assert citation["reflects_amendments"] is False
    assert "Consolidated text from 2012-01-01" in citation["safe_use"]


def test_consolidated_text_is_ranked_first(db, code):
    article(db, code, "100", "Корупција, оригинал.", text_version="original")
    article(db, code, "353", "Корупција, пречистен.", text_version="consolidated")

    assert find_articles(db, ["корупција"], at=NOW)[0].article_number == "353"


def test_the_reading_counts_how_much_is_out_of_date(db, code):
    row = article(db, code, "353", "Корупција.", text_version="original", later_amendments=2)

    reading = legal_reading([article_citation(row, at=NOW)], "corruption")

    assert "1 of them are text as first enacted" in reading["detail"]
