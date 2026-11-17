"""The Assembly register, and the ways reading it goes quietly wrong.

Every test here stands for something that was wrong in a first draft of
`src/ingestion/assembly_fetcher.py` and was found by calling the live site,
not by reading the code. None of them touch the network: the fixtures in
`tests/fixtures/` are recorded responses.

The register is an undocumented endpoint behind an AngularJS front end. It
makes no versioning promise, so the call shapes are pinned here on purpose.
When parliament changes its site these tests fail, which is the point -- the
alternative is an ingester that returns nothing and says nothing.
"""

import datetime
import io
import json
import pathlib
import zipfile

import httpx
import pytest

from src.ingestion.assembly_fetcher import (
    ASSEMBLY_BASE_URL,
    DETAIL_METHOD,
    DETAIL_METHOD_KEY,
    LIST_METHOD,
    LIST_METHOD_KEY,
    AssemblyDocument,
    AssemblyFetcher,
    AssemblyFetchError,
    AssemblyMaterial,
    matching_terms,
    parse_dotnet_date,
    pdf_text,
    request_date,
)

FIXTURES = pathlib.Path(__file__).parent / "fixtures"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def list_response() -> dict:
    return _fixture("assembly_materials_list.json")


@pytest.fixture
def detail_response() -> dict:
    return _fixture("assembly_material_detail.json")


def _fetcher(handler) -> AssemblyFetcher:
    """A fetcher wired to a stub transport, with no delay between calls."""
    client = httpx.Client(transport=httpx.MockTransport(handler), base_url=ASSEMBLY_BASE_URL)
    return AssemblyFetcher(http_client=client, delay_seconds=0)


# ---------------------------------------------------------------- dates


def test_a_dotted_date_is_refused_because_the_register_misreads_it():
    """The whole module turns on this one.

    The site's own interface shows dd.MM.yyyy, so that is the format anyone
    would send. The server reads a dotted date as MM.dd.yyyy. Asking for
    materials since `01.11.2026` returned 485 of them -- it had searched from
    11 January. Asking since `12.11.2026` returned none, because it read
    December, which has not happened. Neither call failed. Both were wrong.

    ISO is parsed correctly, so ISO is the only thing this module will send,
    and a dotted date raises rather than silently fetching the wrong year.
    """
    with pytest.raises(ValueError, match="MM.dd.yyyy"):
        request_date("01.11.2026")


def test_a_date_object_is_formatted_as_iso():
    assert request_date(datetime.date(2026, 11, 1)) == "2026-11-01"
    assert request_date(datetime.datetime(2026, 11, 1, 13, 30)) == "2026-11-01"


def test_no_date_means_no_filter():
    assert request_date(None) is None


def test_an_iso_string_passes_through():
    assert request_date("2026-11-01") == "2026-11-01"


def test_a_dotnet_date_becomes_an_aware_utc_moment():
    moment = parse_dotnet_date("/Date(1794567333000)/")
    assert moment is not None
    assert moment.tzinfo is not None
    assert (moment.year, moment.month, moment.day) == (2026, 11, 13)


def test_the_empty_date_marker_is_not_a_date():
    """`/Date(-62135596800000)/` is year 0001 -- the field was never filled.

    The gazette's own listing returns exactly this for every issue. Treating
    it as a real timestamp puts a 2,000-year-old record at the top of a feed
    sorted by date, which nobody notices until a client does.
    """
    assert parse_dotnet_date("/Date(-62135596800000)/") is None
    assert parse_dotnet_date(None) is None
    assert parse_dotnet_date("") is None


# ---------------------------------------------------- the call contracts


def test_the_list_and_detail_calls_use_the_casing_the_site_uses():
    """`MethodName` for the list, `methodName` for the detail.

    That inconsistency is parliament's, not ours. Normalising it to one
    spelling is the obvious tidy-up and it breaks the call.
    """
    assert LIST_METHOD_KEY == "MethodName"
    assert DETAIL_METHOD_KEY == "methodName"
    assert LIST_METHOD == "GetAllMaterialsForPublicPortal"
    assert DETAIL_METHOD == "GetMaterialDetails"


def test_the_list_payload_carries_every_field_the_site_sends():
    """Including the nulls.

    A payload that merely happens to work today is not the one the site
    sends, and on an undocumented endpoint that difference is what breaks
    without warning later.
    """
    fetcher = AssemblyFetcher(http_client=httpx.Client(), delay_seconds=0)
    payload = fetcher._list_payload(page=2, date_from="2026-11-01")
    fetcher.close()

    expected = {
        "MethodName", "LanguageId", "ItemsPerPage", "CurrentPage", "SearchText",
        "AuthorText", "ActNumber", "StatusGroupId", "MaterialTypeId",
        "ResponsibleCommitteeId", "CoReportingCommittees", "OpinionCommittees",
        "RegistrationNumber", "EUCompatible", "DateFrom", "DateTo",
        "ProcedureTypeId", "InitiatorTypeId", "StructureId",
    }
    assert set(payload) == expected
    assert payload["CurrentPage"] == 2
    assert payload["DateFrom"] == "2026-11-01"


def test_fetching_materials_sends_an_iso_date_and_reads_the_items(list_response):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json=list_response)

    with _fetcher(handler) as fetcher:
        materials = fetcher.fetch_materials(since=datetime.date(2026, 11, 1), max_items=5)

    assert seen["DateFrom"] == "2026-11-01"
    assert seen[LIST_METHOD_KEY] == LIST_METHOD
    assert materials
    assert all(material.material_id for material in materials)
    assert all(material.title for material in materials)


def test_a_non_json_answer_is_an_error_not_an_empty_run():
    """A maintenance page is a 200 with HTML in it.

    Returning no materials from that is indistinguishable from a quiet week
    in parliament, and the run would report success.
    """
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>Site under maintenance</html>")

    with _fetcher(handler) as fetcher:
        with pytest.raises(AssemblyFetchError, match="did not answer with JSON"):
            fetcher.fetch_materials(max_items=1)


# ------------------------------------------------------------- shaping


def test_a_material_gets_a_citable_permalink(list_response):
    material = AssemblyFetcher._material_from_list_item(list_response["Items"][0])
    assert material.material_id in material.url
    assert material.url.startswith("https://www.sobranie.mk/detali-na-materijal.nspx?param=")


def test_the_responsible_author_leads_the_byline():
    """Whoever answers for the bill is named first, then the rest in order.

    Written against a constructed case rather than the fixture on purpose:
    in the recorded response the responsible author happens to be first in
    the author list already, so a fixture-driven version of this test passes
    whether or not the reordering exists. The case the code is here for is
    the one where they are not first.
    """
    material = AssemblyMaterial(
        material_id="x",
        title="t",
        responsible_author="Лидија Петкоска",
        authors=["Тони Јаревски", "Калтрина Беќири", "Лидија Петкоска"],
    )
    assert material.byline == "Лидија Петкоска, Тони Јаревски, Калтрина Беќири"


def test_a_responsible_author_missing_from_the_list_is_still_named_first():
    material = AssemblyMaterial(
        material_id="x", title="t",
        responsible_author="Беким Сали", authors=["Тони Јаревски"],
    )
    assert material.byline == "Беким Сали, Тони Јаревски"


def test_the_recorded_response_still_parses_into_a_byline(list_response):
    """A sanity check against the real shape, separate from the rule above."""
    item = next(
        row for row in list_response["Items"]
        if len(row.get("Authors") or []) > 1 and row.get("ResponsibleAuthor")
    )
    material = AssemblyFetcher._material_from_list_item(item)
    assert material.byline.split(", ")[0] == item["ResponsibleAuthor"]
    assert len(material.byline.split(", ")) == len(item["Authors"])


def test_a_whole_name_in_the_first_name_field_is_not_mangled():
    """A minister arrives as one string with the surname field empty.

    Joining blindly leaves a trailing space; assuming both halves exist drops
    the name. The observed shape is
    "Ѓоко Велковски, министер за социјална политика" in FirstName alone.
    """
    material = AssemblyFetcher._material_from_list_item({
        "Id": "x", "Title": "t",
        "Authors": [{"FirstName": "Ѓоко Велковски, министер", "LastName": ""}],
        "ResponsibleAuthor": "",
    })
    assert material.authors == ["Ѓоко Велковски, министер"]


def test_a_proposer_type_stands_in_when_nobody_is_named():
    material = AssemblyMaterial(
        material_id="x", title="t", proposer_type="Влада на Република Северна Македонија"
    )
    assert material.byline == "Влада на Република Северна Македонија"


def test_expedited_procedure_is_recognised_in_macedonian():
    """Shortened and urgent procedure mean parliament is moving fast.

    That is a story in itself, so it has to survive into the record rather
    than being a string nobody reads.
    """
    assert AssemblyMaterial(material_id="x", title="t", procedure="Скратена постапка").is_expedited
    assert AssemblyMaterial(material_id="x", title="t", procedure="Итна постапка").is_expedited
    assert not AssemblyMaterial(material_id="x", title="t", procedure="Редовна постапка").is_expedited


def test_the_stored_record_is_a_citation(list_response):
    """What gets stored is the facts a reporter would write down anyway.

    Not a copy of parliament's document -- that is fetched separately and
    only for materials somebody is tracking.
    """
    material = AssemblyFetcher._material_from_list_item(list_response["Items"][0])
    citation = material.citation()
    assert material.registration_number in citation
    assert "Датум на прием" in citation
    assert "Усогласено со ЕУ" in citation


# ------------------------------------------------------------ documents


def test_a_document_is_fetched_through_the_proxy_not_its_own_url():
    """`sp.sobranie.mk` is NXDOMAIN -- an internal SharePoint host.

    The `Url` the API hands back cannot be resolved from the public internet
    at all. The first draft of this module fetched it directly and died on
    DNS. The site reaches it through its own `/preview` proxy and so must we.
    """
    document = AssemblyDocument(
        document_id="doc-1",
        title="Целосен текст",
        url="https://sp.sobranie.mk/sites/2023/materials/639/Documents/639.docx",
        document_type_id=7,
    )
    fetch_url = document.fetch_url()
    assert fetch_url.startswith("https://www.sobranie.mk/preview?id=doc-1")
    assert "sp.sobranie.mk" not in fetch_url.split("&url=")[0]
    assert "method=GetDocumentContent" in fetch_url
    assert "%3A%2F%2F" in fetch_url, "the inner URL has to be percent-encoded"


def test_only_the_full_text_document_is_the_one_worth_reading():
    """Type 7 is "Целосен текст на материјалот".

    The others are the notice to MPs and committee paperwork, which would
    bulk out the record with covering letters.
    """
    full_text = AssemblyDocument("a", "t", "u", document_type_id=7)
    notice = AssemblyDocument("b", "t", "u", document_type_id=9)
    assert full_text.is_full_text
    assert not notice.is_full_text


def test_the_document_proxy_returns_pdf_whatever_the_stored_extension(detail_response):
    """Parliament stores .doc and .docx; the proxy converts both to PDF.

    An earlier draft keyed off the extension and refused to read anything
    ending `.doc`, which would have skipped real full texts for no reason.
    Nothing here may depend on the extension.
    """
    documents = detail_response.get("Documents") or []
    assert documents, "fixture should carry at least one document"
    for document in documents:
        parsed = AssemblyDocument(
            document_id=document["Id"], title=document["Title"], url=document["Url"],
            document_type_id=document.get("DocumentTypeId"),
        )
        assert "method=GetDocumentContent" in parsed.fetch_url()


def test_reading_a_document_that_is_not_a_pdf_is_an_error():
    with pytest.raises(AssemblyFetchError, match="could not read the document as PDF"):
        pdf_text(b"this is not a pdf")


def test_a_docx_payload_is_not_silently_accepted():
    """If the proxy ever stops converting, we want to hear about it.

    A .docx arriving where a PDF was expected should raise, not produce an
    empty string that gets stored as the material's text.
    """
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<w:document/>")
    with pytest.raises(AssemblyFetchError):
        pdf_text(buffer.getvalue())


def test_a_material_with_no_full_text_yields_no_text(detail_response):
    """An item that is still only a notice has nothing to read yet."""
    def handler(request: httpx.Request) -> httpx.Response:
        body = dict(detail_response)
        body["Documents"] = [
            doc for doc in (detail_response.get("Documents") or [])
            if doc.get("DocumentTypeId") != 7
        ]
        return httpx.Response(200, json=body)

    material = AssemblyMaterial(material_id="x", title="t")
    with _fetcher(handler) as fetcher:
        fetcher.fetch_detail(material)
        assert fetcher.fetch_full_text(material) == ""


# ------------------------------------------------------------- matching


def test_a_watchlist_term_matches_across_alphabets():
    """A client writes "Jarevski"; parliament writes "Јаревски".

    Everything else in the product matches across the two scripts, and a
    register entry that only matched in one alphabet is a match missed.
    """
    material = AssemblyMaterial(
        material_id="x",
        title="Предлог на закон за концесии",
        responsible_author="Тони Јаревски",
        authors=["Тони Јаревски"],
    )
    assert matching_terms(material, ["Jarevski"]) == ["Jarevski"]
    assert matching_terms(material, ["концесии"]) == ["концесии"]
    assert matching_terms(material, ["енергетика"]) == []


def test_matching_reads_the_citation_not_the_document():
    """The decision is whether the document is worth downloading at all.

    Matching on text we have not fetched yet would be circular.
    """
    material = AssemblyMaterial(
        material_id="x", title="Нешто друго", registration_number="08-1/1",
        full_text="ова содржи концесии",
    )
    assert matching_terms(material, ["концесии"]) == []


# ------------------------------------------------------- the whole shape


def test_a_material_becomes_an_article_the_pipeline_recognises(list_response):
    """`platform`/`external_id` carry the GUID.

    That is how a second run recognises a material it already stored, the
    same way the Facebook fetcher keys on a post id. Without it the register
    would re-ingest everything whenever a title was edited.
    """
    with _fetcher(lambda request: httpx.Response(200, json={})) as fetcher:
        material = AssemblyFetcher._material_from_list_item(list_response["Items"][0])
        raw = fetcher.to_raw_article(material)

    assert raw.platform == "sobranie"
    assert raw.external_id == material.material_id
    assert raw.ingestion_method == "assembly"
    assert raw.source_type == "government"
    assert raw.language == "mk"
    assert raw.url == material.url
    assert raw.published_at == material.registration_date


def test_the_document_text_is_added_under_the_citation_not_instead_of_it(list_response):
    """Both, in that order.

    The citation is the part a reporter cites and the part that survives if
    parliament reorganises its document store.
    """
    with _fetcher(lambda request: httpx.Response(200, json={})) as fetcher:
        material = AssemblyFetcher._material_from_list_item(list_response["Items"][0])
        material.full_text = "ЧЛЕН 1\nНешто за концесии."
        raw = fetcher.to_raw_article(material)

    assert raw.content.startswith(material.citation())
    assert "ЧЛЕН 1" in raw.content


def test_the_fetcher_takes_its_identity_from_country_config():
    """Name, URL and reliability belong beside every other source."""
    fetcher = AssemblyFetcher.from_config({
        "assembly": {
            "name": "Тест Собрание",
            "url": "https://example.test",
            "reliability_score": 0.9,
            "page_size": 25,
            "delay_seconds": 0,
        }
    })
    try:
        assert fetcher.source_name == "Тест Собрание"
        assert fetcher.base_url == "https://example.test"
        assert fetcher.source_reliability == 0.9
        assert fetcher.page_size == 25
    finally:
        fetcher.close()


def test_the_fetcher_identifies_itself_and_refuses_training():
    """sobranie.mk serves `ai-train=no, use=reference`.

    Reference is the use we wanted anyway, but an anonymous fetcher hammering
    a public service is how the `Allow: /` that makes this possible gets
    withdrawn.
    """
    from src.ingestion.assembly_fetcher import USER_AGENT

    assert "NewsIntel" in USER_AGENT
    assert "does not train" in USER_AGENT

    fetcher = AssemblyFetcher()
    try:
        assert fetcher.delay > 0, "a default of no delay is how a service gets hammered"
    finally:
        fetcher.close()
