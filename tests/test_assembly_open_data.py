"""The Assembly's open data portal, and the field that lies.

Everything here stands for something found by reading the live datasets
rather than the code. No test touches the network; `tests/fixtures/` holds
recorded samples.

The largest finding has its own section below: the questions dataset ships a
`ShortAnswer` field containing no answers. Storing it would have had this
product attribute an MP's own question to a minister as that minister's
reply -- a fabricated quote, in the feature whose entire job is attribution.
"""

import datetime
import json
import pathlib

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.ingestion.assembly_open_data import (
    ANSWERED_STATUSES,
    alias_surface,
    CRAWL_DELAY_SECONDS,
    DISALLOWED_PATH,
    TITLE_LIMIT,
    AssemblyOpenDataFetcher,
    MemberOfParliament,
    ParliamentaryQuestion,
    parse_member,
    parse_question,
)
from src.ingestion.rss_fetcher import normalize_url
from src.models.database import Article, Source, create_all_tables
from src.processing.pipeline import ProcessingPipeline

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
MODULE = pathlib.Path(__file__).parents[1] / "src" / "ingestion" / "assembly_open_data.py"


def _executable_source(path: pathlib.Path) -> str:
    """The module's code with comments and docstrings removed.

    Both explain what this module refuses to do, and quote the things it
    refuses to touch, so a naive substring search over the raw file finds
    the explanation and calls it a violation.
    """
    import ast

    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                node.body.pop(0)
    return ast.unparse(tree)


@pytest.fixture
def member_rows() -> list[dict]:
    return json.loads((FIXTURES / "assembly_members.json").read_text(encoding="utf-8"))


@pytest.fixture
def question_rows() -> list[dict]:
    return json.loads((FIXTURES / "assembly_questions.json").read_text(encoding="utf-8"))


# ------------------------------------------- the field that holds no answers


def test_the_answer_field_is_never_read(question_rows):
    """`ShortAnswer` is in every row and must never reach a stored record.

    Measured over the live dataset: of 796 questions marked answered, 784
    hold a copy of the question text and the remaining 12 hold the string
    "Одговор на пратеничко прашање", which is the title of a document rather
    than anything it says. Not one is an answer.
    """
    assert any("ShortAnswer" in row for row in question_rows), (
        "fixture should still carry the field, so this test stays meaningful"
    )

    # Asserting the answer text is absent from the record would prove
    # nothing: it is a copy of the question, which the record does contain.
    # What matters is that no code path reads the key.
    code = _executable_source(MODULE)
    assert "ShortAnswer" not in code, (
        "reading this field attributes the MP's own question to the minister"
    )

    for row in question_rows:
        question = parse_question(row)
        assert not hasattr(question, "answer")


def test_the_parsed_question_has_no_answer_attribute():
    """Nothing downstream can reach for one, because there is nowhere to look."""
    fields = ParliamentaryQuestion.__dataclass_fields__
    assert not any("answer" in name.lower() for name in fields), (
        f"a field that sounds like an answer invites someone to fill it: {list(fields)}"
    )


def test_an_answered_question_says_the_text_is_not_published(question_rows):
    """What we can honestly say is that an answer exists somewhere else."""
    answered = next(
        (parse_question(row) for row in question_rows
         if (row.get("Status") or "").strip().lower() in ANSWERED_STATUSES),
        None,
    )
    assert answered is not None, "fixture should carry an answered question"
    record = answered.record()
    assert answered.status in record
    assert "не е објавен во овој податочен сет" in record


def test_status_decides_whether_it_was_answered():
    for status in ("Одговорено", "Писмен одговор", "одговорено"):
        assert ParliamentaryQuestion("i", "mp", "q", status=status).was_answered
    assert not ParliamentaryQuestion("i", "mp", "q", status="Доставено").was_answered


# ----------------------------------------------------------- robots and pace


def test_nothing_builds_a_url_under_the_disallowed_path():
    """The portal's robots.txt disallows `/api/` for every user agent.

    CKAN's API would answer dataset discovery in one call, which is exactly
    why it is worth a test: the convenient path is the forbidden one.
    """
    import re

    code = _executable_source(MODULE)
    # The constant that names the path is the one permitted mention.
    # Quote style is whatever `ast.unparse` chose, so match either.
    code = re.sub(r"""DISALLOWED_PATH\s*=\s*['"][^'"]*['"]""", "", code)
    assert DISALLOWED_PATH not in code, (
        "this module must not construct a URL under the path the portal "
        "disallows; read the dataset page for the download link instead"
    )


def test_the_crawl_delay_matches_what_the_portal_asks_for():
    assert CRAWL_DELAY_SECONDS == 10.0
    fetcher = AssemblyOpenDataFetcher()
    try:
        assert fetcher.delay == CRAWL_DELAY_SECONDS
    finally:
        fetcher.close()


def test_the_download_link_comes_from_the_dataset_page():
    """Discovery reads the dataset's own HTML, which is not disallowed."""
    page = (
        '<html><a href="/dataset/pkg-1/resource/res-1/download/mps.json">'
        "Преземете</a></html>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert DISALLOWED_PATH not in request.url.path
        return httpx.Response(200, text=page)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    fetcher = AssemblyOpenDataFetcher(http_client=client, delay_seconds=0)
    try:
        url = fetcher.resource_url("pratenici-2024-2028")
    finally:
        fetcher.close()
    assert url.endswith("/download/mps.json")
    assert url.startswith("https://opendata.sobranie.mk/")


def test_a_page_without_a_download_link_is_an_error():
    from src.ingestion.assembly_fetcher import AssemblyFetchError

    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html></html>"))
    )
    fetcher = AssemblyOpenDataFetcher(http_client=client, delay_seconds=0)
    try:
        with pytest.raises(AssemblyFetchError, match="no download link"):
            fetcher.resource_url("pratenici-2024-2028")
    finally:
        fetcher.close()


# ------------------------------------------------------------ personal data


def test_personal_details_are_not_carried(member_rows):
    """The dataset gives each MP's date of birth and personal email.

    Neither bears on what a politician does in office, so neither is read.
    Name, party and constituency are the public facts about a public role.
    """
    row = member_rows[0]
    assert "DateOfBirth" in row and "Email" in row, "fixture should still carry them"

    member = parse_member(row)
    fields = MemberOfParliament.__dataclass_fields__
    assert not any(
        word in name.lower() for name in fields for word in ("birth", "email", "gender")
    ), f"carried fields: {list(fields)}"

    stored = f"{member.full_name}{member.party}{member.constituency}"
    assert row["DateOfBirth"] not in stored
    assert row["Email"] not in stored


def test_a_member_keeps_the_facts_of_the_public_role(member_rows):
    member = parse_member(member_rows[0])
    assert member.full_name
    assert member.party
    assert member.user_id


# ---------------------------------------------------------------- aliases


def test_registry_aliases_match_the_shape_the_registry_already_uses():
    """Surname, transliterated full name, transliterated surname.

    Copied from the hand-written entries rather than invented, so a
    generated entry sits beside a curated one without looking foreign.
    """
    member = MemberOfParliament("id", "Љупчо Николовски", party="СДСМ")
    assert member.registry_aliases() == [
        "Николовски", "Ljupcho Nikolovski", "Nikolovski"
    ]


def test_the_full_name_is_not_repeated_as_its_own_alias():
    member = MemberOfParliament("id", "Мицкоски")
    assert "Мицкоски" not in member.registry_aliases()


# ----------------------------------------------------------- the stored record


def test_the_question_id_survives_url_normalisation():
    """A query parameter, not a fragment.

    `normalize_url` strips fragments before deduplication. With the id in a
    fragment every question normalised to the same URL, and a first run of
    915 questions reported "1 new, 914 already held" while looking healthy.
    """
    question = ParliamentaryQuestion("abc-123", "МП", "Прашање?")
    fetcher = AssemblyOpenDataFetcher(http_client=httpx.Client(), delay_seconds=0)
    try:
        raw = fetcher.to_raw_article(question)
    finally:
        fetcher.close()

    assert "#" not in raw.url
    assert "abc-123" in normalize_url(raw.url), (
        "the id has to survive normalisation or every question deduplicates "
        "onto the same row"
    )


def test_the_title_is_the_question_not_a_filing_label():
    """Two questions from one MP to one minister must not share a title.

    They did: the title was "Пратеничко прашање од {MP} до {addressee}". That
    reads as a label rather than news, and the pipeline's same-source fuzzy
    title check then treated hundreds of distinct questions as repeats.
    """
    first = ParliamentaryQuestion("1", "Иван", "Колку лица се ангажирани?", to_user="Министерот")
    second = ParliamentaryQuestion("2", "Иван", "Кога ќе биде готов патот?", to_user="Министерот")
    assert first.headline() != second.headline()
    assert "Колку лица" in first.headline()


def test_a_long_question_is_cut_at_a_word_with_a_mark():
    question = ParliamentaryQuestion("1", "Иван", "збор " * 200)
    headline = question.headline()
    assert len(headline) <= TITLE_LIMIT + 1
    assert headline.endswith("…")


def test_a_question_with_no_text_still_gets_a_title():
    question = ParliamentaryQuestion("1", "Иван", "", to_user="Министерот")
    assert "Иван" in question.headline()


def test_who_asked_and_who_was_asked_are_in_the_record():
    question = ParliamentaryQuestion(
        "1", "Иван Петров", "Кога?", to_user="Министерот за финансии"
    )
    record = question.record()
    assert "Иван Петров" in record
    assert "Министерот за финансии" in record


def test_a_question_without_a_sitting_date_gets_no_invented_one(question_rows):
    """289 of 915 questions carry no date.

    A made-up one would put the question in a coverage window it does not
    belong to, which is worse than an absent date.
    """
    undated = next((row for row in question_rows if not row.get("SittingDate")), None)
    assert undated is not None, "fixture should carry an undated question"

    fetcher = AssemblyOpenDataFetcher(http_client=httpx.Client(), delay_seconds=0)
    try:
        raw = fetcher.to_raw_article(parse_question(undated))
    finally:
        fetcher.close()
    assert raw.published_at is None


def test_a_sitting_date_is_read_when_there_is_one(question_rows):
    dated = next((row for row in question_rows if row.get("SittingDate")), None)
    assert dated is not None
    question = parse_question(dated)
    assert isinstance(question.sitting_date, datetime.datetime)
    assert question.sitting_date.tzinfo is not None


# ------------------------------------ a record with an id is not a fuzzy guess


def _session():
    engine = create_engine("sqlite://")
    create_all_tables(engine)
    return sessionmaker(bind=engine)()


class _IngestOnly(ProcessingPipeline):
    """Ingestion needs no summarizer, categorizer or entity extractor."""

    def __init__(self, session):
        self.session = session
        self.enable_ai = False


def test_records_carrying_their_own_id_skip_the_fuzzy_title_check():
    """Parliament puts one question to three ministers.

    Three distinct acts, three distinct ids, three records. The fuzzy
    same-source title heuristic threw two of them away -- and because it
    compares against a window of recent articles, which two changed between
    runs, so re-running the same data kept storing a few more each time.

    The heuristic exists for feeds with no id, where the same story arrives
    twice with a reworded headline. A record that carries its source's own
    id has exact identity and nothing to guess at.
    """
    session = _session()
    fetcher = AssemblyOpenDataFetcher(http_client=httpx.Client(), delay_seconds=0)
    try:
        asked = "Дали министерството има сознанија за азбестните цевки?"
        questions = [
            ParliamentaryQuestion("id-1", "Иван", asked, to_user="Министерот за здравство"),
            ParliamentaryQuestion("id-2", "Иван", asked, to_user="Министерот за животна средина"),
            ParliamentaryQuestion("id-3", "Иван", asked, to_user="Министерот за транспорт"),
        ]
        raw_articles = [fetcher.to_raw_article(question) for question in questions]
    finally:
        fetcher.close()

    pipeline = _IngestOnly(session)
    first = pipeline.ingest_articles(raw_articles)
    assert first["new"] == 3, (
        f"three distinct parliamentary acts, {first['new']} stored "
        f"({first['duplicate_fuzzy']} discarded as fuzzy duplicates)"
    )

    second = pipeline.ingest_articles(raw_articles)
    assert second["new"] == 0, "a second run of the same data must store nothing"
    assert session.query(Article).count() == 3


def test_a_feed_without_ids_still_gets_the_fuzzy_check():
    """The change above must not switch the heuristic off for RSS.

    Those feeds are what it was written for: the same story arriving twice
    with a reworded headline and no id to tell them apart.
    """
    from src.ingestion.rss_fetcher import RawArticle

    session = _session()
    pipeline = _IngestOnly(session)

    def article(url: str, title: str, body: str) -> RawArticle:
        return RawArticle(
            url=url, title=title, content=body,
            source_name="Тест", source_url="https://news.test",
            source_country_code="mk", language="mk",
            published_at=datetime.datetime(2026, 11, 10, 9, 0),
        )

    # Different bodies on purpose: identical ones hash the same and would
    # deduplicate exactly, before the heuristic under test ever runs.
    pipeline.ingest_articles([article(
        "https://news.test/a", "Владата донесе одлука за концесии",
        "Владата denes донесе одлука за концесии во енергетиката.",
    )])
    stats = pipeline.ingest_articles([article(
        "https://news.test/b", "Владата донесе одлука за концесии",
        "Одлуката за концесии беше донесена на вчерашната седница на Владата.",
    )])
    assert stats["duplicate_fuzzy"] == 1, (
        "an id-less feed still needs the title heuristic"
    )


def test_the_fetcher_takes_its_settings_from_country_config():
    fetcher = AssemblyOpenDataFetcher.from_config({
        "assembly": {
            "open_data": {
                "url": "https://example.test",
                "members_dataset": "mps",
                "questions_dataset": "questions",
                "crawl_delay_seconds": 0,
            }
        }
    })
    try:
        assert fetcher.base_url == "https://example.test"
        assert fetcher.members_dataset == "mps"
        assert fetcher.questions_dataset == "questions"
    finally:
        fetcher.close()


# ------------------------------------------- an alias that points at two people

from src.ingestion.assembly_open_data import registry_proposals  # noqa: E402


def _members(*names: str) -> list[MemberOfParliament]:
    return [MemberOfParliament(f"id-{i}", name) for i, name in enumerate(names)]


def test_a_unique_surname_is_offered_only_beside_the_full_name():
    """The press writes the surname, so it is the alias worth having.

    It is not worth having bare. A surname on its own belongs to everyone in
    the country who has it, so it is offered with a guard: it may fire inside
    a piece that also names the person in full, and stays silent in one that
    does not. The full name itself needs no guard.
    """
    proposals = registry_proposals(_members("Миле Лефков"), [])
    assert proposals[0]["aliases"] == [
        {
            "value": "Лефков",
            "requires_any_in_document": ["Миле Лефков", "Mile Lefkov"],
        },
        "Mile Lefkov",
        {
            "value": "Lefkov",
            "requires_any_in_document": ["Миле Лефков", "Mile Lefkov"],
        },
    ]


def test_a_surname_shared_with_an_existing_entry_is_withheld():
    """An ambiguous alias is worse than a missing one.

    It does not fail; it silently files one politician's coverage under
    another's name. The registry's validator rejects these outright, which
    is how the first run of 112 MPs was caught.
    """
    existing = [{"name": "Оливер Спасовски", "type": "person", "aliases": ["Спасовски"]}]
    proposals = registry_proposals(_members("Емил Спасовски"), existing)
    assert proposals[0]["aliases"] == ["Emil Spasovski"]
    assert proposals[0]["_dropped"]["Спасовски"] == "shared with Оливер Спасовски"


def test_two_incoming_members_sharing_a_surname_rule_each_other_out():
    """Neither wins by being first in the file."""
    proposals = registry_proposals(_members("Муса Џафери", "Мевмед Џафери"), [])
    for proposal in proposals:
        assert "Џафери" not in proposal["aliases"]
        assert proposal["aliases"] == [f"{_latin(proposal['name'])}"]


def _latin(name: str) -> str:
    from src.ingestion.assembly_open_data import _title_case
    from src.search.normalization import cyrillic_to_latin

    return _title_case(cyrillic_to_latin(name))


def test_the_ambiguity_check_folds_the_two_alphabets():
    """`Милевски` and `Milevski` are one surname, not two.

    The registry's own validator keys on a casefolded string, so it sees
    them as different and does not object to giving one to each of two
    people. The product searches across scripts, so that arrangement
    resolves the same surname to a different politician depending on which
    alphabet the query was typed in. This was live for one MP before it was
    caught: the curated entry for Горан Милевски carries "Милевски" but not
    the bare Latin form, so "Milevski" looked unclaimed.
    """
    existing = [{
        "name": "Горан Милевски", "type": "person",
        "aliases": ["Милевски", "Goran Milevski"],
    }]
    proposals = registry_proposals(_members("Пеце Милевски"), existing)
    assert proposals[0]["aliases"] == ["Pece Milevski"]
    assert set(proposals[0]["_dropped"]) == {"Милевски", "Milevski"}


def test_somebody_already_in_the_registry_is_not_proposed_again():
    existing = [{"name": "Христијан Мицкоски", "type": "person", "aliases": ["Мицкоски"]}]
    assert registry_proposals(_members("Христијан Мицкоски"), existing) == []


def test_somebody_held_only_as_an_alias_is_not_proposed_again():
    """A person can be in the registry under another entry's alias list."""
    existing = [{"name": "Talat Xhaferi", "type": "person", "aliases": ["Талат Џафери"]}]
    assert registry_proposals(_members("Талат Џафери"), existing) == []


def test_a_hyphenated_surname_is_guarded_in_both_alphabets():
    """The transliteration loses the hyphen, and nearly lost the guard with it.

    "Адили-Емини" is one whitespace-separated word and "Adili Emini" is two,
    so a rule counting whitespace calls the Latin form as long as the full
    name and leaves it bare. It shipped that way on the first attempt. The
    words are what the matcher splits on, and by that count both are two.
    """
    proposals = registry_proposals(_members("Ваљбона Адили-Емини"), [])
    guarded = {
        alias_surface(alias)
        for alias in proposals[0]["aliases"]
        if isinstance(alias, dict)
    }
    assert guarded == {"Адили-Емини", "Adili Emini"}


def test_a_surname_that_is_an_ordinary_word_is_refused_outright():
    """Зиадин Села's surname is the plural of "село", village.

    Ten matches in the legal corpus, all of them villages. A guard asks
    whether the piece names him, and a piece that does may still be about
    villages, so the guard is no answer here. He keeps his full names.
    """
    proposals = registry_proposals(_members("Зиадин Села"), [])
    assert proposals[0]["aliases"] == ["Ziadin Sela"]
    assert proposals[0]["_dropped"]["Села"] == "an ordinary Macedonian word"


def test_refusing_an_ordinary_word_refuses_its_transliteration_too():
    """Otherwise the word walks back in through the other alphabet."""
    proposals = registry_proposals(_members("Зиадин Села"), [])
    assert "Sela" not in {
        alias_surface(alias) for alias in proposals[0]["aliases"]
    }
    assert proposals[0]["_dropped"]["Sela"] == "an ordinary Macedonian word"


def test_a_guard_names_the_person_in_both_alphabets():
    """A reader of Albanian-language press writes the Latin form, not the
    Cyrillic one. A guard listing only the Cyrillic full name would refuse
    the surname in exactly the coverage where it is most needed.
    """
    proposals = registry_proposals(_members("Миле Лефков"), [])
    guard = proposals[0]["aliases"][0]["requires_any_in_document"]
    assert guard == ["Миле Лефков", "Mile Lefkov"]
