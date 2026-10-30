"""Importing a free law corpus without pretending it is current law.

The corpus holds consolidated text for about a hundred laws out of
fifteen hundred. For the rest it holds the text as first enacted plus
separate amending acts, with no link between them. Imported naively,
the product would quote 1996 wording as the law today -- fluent,
confident and wrong, which is the failure the whole legal feature
exists to avoid.

Two rules carry that weight: amending acts are not articles, and an
article with amendments behind it says so.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from import_legal_corpus import (  # noqa: E402
    amended_law_title,
    amendment_dates,
    amendments_after,
    import_records,
    load_corpus,
    parse_articles,
    parse_front_matter,
)
from src.models.database import (  # noqa: E402
    LegalArticle,
    LegalDocument,
    LegalSourceStatus,
    create_all_tables,
    get_engine,
    get_session_factory,
)

BASE_LAW = """---
title: "Закон за материјално обезбедување"
identifier: "Службен весник на РМ 13/1996"
ldbis_id: 4233
type: act
language: mk
date: 1996-03-15
in_force_from: 1996-03-23
status: in_force
text_version: original
source: "https://ldbis.pravda.gov.mk/PregledNaZakon.aspx?id=4233"
---

# Закон за материјално обезбедување

### ЗАКОН

#### Член 1

Со овој закон се уредува материјалното обезбедување.

#### Член 2

Корисник на правото е лице кое ги исполнува условите.
"""

AMENDING_ACT = """---
title: "Закон за изменување и дополнување на Законот за материјално обезбедување"
identifier: "Службен весник на РМ 19/1999"
language: mk
date: 1999-04-01
in_force_from: 1999-04-08
status: in_force
text_version: amendment
---

# Закон за изменување и дополнување

#### Член 1

Во Законот за материјално обезбедување, во членот 2 зборот се заменува.
"""

CONSOLIDATED = """---
title: "Кривичен законик"
identifier: "Службен весник на РМ 37/1996"
language: mk
date: 2004-03-01
in_force_from: 2004-03-23
status: in_force
text_version: consolidated
---

# Кривичен законик

#### Член 353

Службено лице кое ќе прибави корист, се казнува со затвор.
"""


@pytest.fixture
def corpus(tmp_path) -> Path:
    root = tmp_path / "mk"
    (root / "zakoni" / "1996").mkdir(parents=True)
    (root / "zakoni" / "1999").mkdir(parents=True)
    (root / "zakoni" / "1996" / "base.md").write_text(BASE_LAW, encoding="utf-8")
    (root / "zakoni" / "1999" / "amend.md").write_text(AMENDING_ACT, encoding="utf-8")
    (root / "zakoni" / "1996" / "code.md").write_text(CONSOLIDATED, encoding="utf-8")
    (root / "README.md").write_text("# not a law", encoding="utf-8")
    return root


@pytest.fixture
def db(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path / 'import.db'}")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()


def run(db, corpus):
    records = load_corpus(corpus)
    stats = import_records(db, records, amendment_dates(records))
    db.commit()
    return stats


def test_front_matter_and_articles_are_read(corpus):
    meta, body = parse_front_matter((corpus / "zakoni" / "1996" / "base.md").read_text(encoding="utf-8"))

    assert meta["title"] == "Закон за материјално обезбедување"
    assert meta["text_version"] == "original"
    assert [number for number, _ in parse_articles(body)] == ["1", "2"]


def test_the_readme_is_not_imported_as_a_law(corpus):
    assert all(record["path"].name != "README.md" for record in load_corpus(corpus))


def test_an_amending_act_is_not_stored_as_articles(db, corpus):
    """Its "Член 1" is an instruction to edit a law. Retrieved beside
    real provisions it would read as one."""
    stats = run(db, corpus)

    assert stats["skipped_amendments"] == 1
    texts = [row.text for row in db.query(LegalArticle).all()]
    assert not any("се заменува" in text for text in texts)


def test_the_base_law_and_the_code_are_imported(db, corpus):
    run(db, corpus)

    titles = {row.title for row in db.query(LegalDocument).all()}
    assert titles == {"Закон за материјално обезбедување", "Кривичен законик"}
    assert db.query(LegalArticle).count() == 3


def test_an_original_text_records_the_amendments_behind_it(db, corpus):
    """Without this the product quotes 1996 wording as current law."""
    run(db, corpus)

    articles = (
        db.query(LegalArticle)
        .join(LegalDocument)
        .filter(LegalDocument.title == "Закон за материјално обезбедување")
        .all()
    )

    assert articles
    assert all(row.later_amendments == 1 for row in articles)
    assert all(row.text_version == "original" for row in articles)


def test_a_law_with_no_amendments_says_zero(db, corpus):
    run(db, corpus)

    code = (
        db.query(LegalArticle)
        .join(LegalDocument)
        .filter(LegalDocument.title == "Кривичен законик")
        .first()
    )

    assert code.later_amendments == 0
    assert code.text_version == "consolidated"


def test_everything_lands_as_needing_review(db, corpus):
    """Nothing here has been checked against the gazette."""
    run(db, corpus)

    statuses = {row.source_status for row in db.query(LegalArticle).all()}
    assert statuses == {LegalSourceStatus.NEEDS_REVIEW}


def test_in_force_dates_and_citations_are_carried(db, corpus):
    run(db, corpus)
    row = db.query(LegalArticle).filter(LegalArticle.article_number == "353").first()

    assert row.in_force_from.date().isoformat() == "2004-03-23"
    assert row.official_reference == "Службен весник на РМ 37/1996"


def test_the_article_is_searchable_in_both_scripts(db, corpus):
    from src.intelligence.legal_articles import find_articles

    run(db, corpus)

    assert find_articles(db, ["корист"], at=None)
    assert find_articles(db, ["korist"], at=None)


def test_importing_twice_changes_nothing(db, corpus):
    first = run(db, corpus)
    before = db.query(LegalArticle).count()
    second = run(db, corpus)

    assert first["articles"] == 3
    assert second["articles"] == 0
    assert db.query(LegalArticle).count() == before
    assert db.query(LegalDocument).count() == 2


@pytest.mark.parametrize("title,expected", [
    ("Закон за изменување и дополнување на Законот за материјално обезбедување",
     "закон за материјално обезбедување"),
    ("Закон за изменување на Законот за кривична постапка",
     "закон за кривична постапка"),
    # A base law is not an amendment, however long its title.
    ("Закон за материјално обезбедување на учесниците", None),
    ("Кривичен законик", None),
])
def test_the_amended_law_is_read_from_the_title(title, expected):
    assert amended_law_title(title) == expected


CONSOLIDATED_SAME_TITLE = """---
title: "Закон за материјално обезбедување"
identifier: "Службен весник на РМ 44/2011"
language: mk
date: 2011-04-01
in_force_from: 2011-04-08
status: in_force
text_version: consolidated
---

# Закон за материјално обезбедување

#### Член 2

Корисник е лице кое ги исполнува новите услови.
"""


def test_consolidated_text_replaces_the_original_under_the_same_title(db, corpus, tmp_path):
    """54 laws in the real corpus appear under one title in both
    versions. In path order the older original claimed the article
    numbers and the consolidated text was dropped as a duplicate --
    the wrong text winning, silently."""
    (corpus / "zakoni" / "2011").mkdir(parents=True)
    (corpus / "zakoni" / "2011" / "consolidated.md").write_text(
        CONSOLIDATED_SAME_TITLE, encoding="utf-8",
    )

    run(db, corpus)

    article_two = (
        db.query(LegalArticle)
        .join(LegalDocument)
        .filter(
            LegalDocument.title == "Закон за материјално обезбедување",
            LegalArticle.article_number == "2",
        )
        .one()
    )

    assert article_two.text_version == "consolidated"
    assert "новите услови" in article_two.text
    assert article_two.in_force_from.date().isoformat() == "2011-04-08"


def test_an_original_never_overwrites_a_consolidated_article(db, corpus):
    """The upgrade goes one way only, so the outcome does not depend on
    which file the walk reached first."""
    (corpus / "zakoni" / "2011").mkdir(parents=True)
    (corpus / "zakoni" / "2011" / "consolidated.md").write_text(
        CONSOLIDATED_SAME_TITLE, encoding="utf-8",
    )
    run(db, corpus)
    run(db, corpus)

    article_two = (
        db.query(LegalArticle)
        .join(LegalDocument)
        .filter(
            LegalDocument.title == "Закон за материјално обезбедување",
            LegalArticle.article_number == "2",
        )
        .one()
    )

    assert article_two.text_version == "consolidated"


import datetime as _dt


@pytest.mark.parametrize("text_date,amendment_dates_,expected", [
    # A 2012 consolidation already contains the 2010 amendment.
    (_dt.datetime(2012, 1, 1), [_dt.datetime(2010, 1, 1)], 0),
    # But not the 2015 one.
    (_dt.datetime(2012, 1, 1), [_dt.datetime(2015, 1, 1)], 1),
    (_dt.datetime(2012, 1, 1), [_dt.datetime(2010, 1, 1), _dt.datetime(2015, 1, 1)], 1),
    # Unknown text date: warn about all of them, which is the safe way
    # to be wrong.
    (None, [_dt.datetime(2010, 1, 1), _dt.datetime(2015, 1, 1)], 2),
])
def test_only_amendments_after_the_text_count(text_date, amendment_dates_, expected):
    """Counting every amending act made a current consolidation look
    stale; counting none would let a superseded one pass as current."""
    assert amendments_after(amendment_dates_, text_date) == expected


def test_a_superseded_consolidation_is_warned_about(db, corpus):
    """The hole found on real data: a consolidated article with
    amendments after it showed no warning at all."""
    from src.intelligence.legal_articles import article_citation

    (corpus / "zakoni" / "2011").mkdir(parents=True)
    (corpus / "zakoni" / "2011" / "consolidated.md").write_text(
        CONSOLIDATED_SAME_TITLE.replace("2011-04-08", "1997-01-01"), encoding="utf-8",
    )
    run(db, corpus)

    article_two = (
        db.query(LegalArticle)
        .join(LegalDocument)
        .filter(
            LegalDocument.title == "Закон за материјално обезбедување",
            LegalArticle.article_number == "2",
        )
        .one()
    )
    citation = article_citation(article_two)

    assert article_two.text_version == "consolidated"
    assert article_two.later_amendments == 1
    assert citation["reflects_amendments"] is False
    assert "Consolidated text" in citation["safe_use"]


def test_a_rerun_corrects_an_amendment_count_it_got_wrong_before(db, corpus):
    """Idempotent is not the same as self-correcting. The rule for
    counting amendments changed once already, and a re-run that cannot
    fix its own stored answer leaves the old one looking authoritative."""
    run(db, corpus)
    stale = (
        db.query(LegalArticle)
        .join(LegalDocument)
        .filter(LegalDocument.title == "Закон за материјално обезбедување")
        .first()
    )
    stale.later_amendments = 99
    db.commit()

    stats = run(db, corpus)

    assert stats["recounted"] >= 1
    db.refresh(stale)
    assert stale.later_amendments == 1
