"""Собрание (Assembly) materials ingestion.

The register at `sobranie.mk/materijali-parlament.nspx` lists everything put
before parliament: draft laws, consolidated texts, ratifications, budgets,
confidence motions, the Assembly's own appointments and dismissals. Each item
carries an archive number, a date, the proposers by name, its reading stage
and the responsible committee, and each has a stable permalink.

Why this and not the official gazette first: this is free, needs no account
and no certificate, is current to within days, and its attached documents are
Word files rather than scans, so no OCR. What it cannot give us is the
*published* act with its gazette issue number, nor anything the executive does
without parliament. See `docs/IDEA_BACKLOG.md` entries 2 and 4.

**How the site talks to itself.** It is an AngularJS front end over one
generic endpoint, `POST /Routing/MakePostRequest`, which dispatches on a
method name in the JSON body. There is no documented API and no versioning
promise, so this module pins the two call shapes it uses and the tests assert
them exactly: if the site changes, a test fails rather than the ingester
quietly returning nothing.

**What we may do with it.** `sobranie.mk` serves a Cloudflare-managed
robots.txt: `Allow: /` for everyone, with
`Content-Signal: search=yes, ai-train=no, use=reference`, declared as an
express reservation under Article 4 of EU Directive 2019/790. So: fetch at a
human pace under an honest user agent, cite and link back, write our own
words, and never train on any of it. `ai-input` is unspecified, which under
the signal's own rules neither grants nor restricts it.

We take the register metadata for everything, because it is small and it is
the citation we actually want. We download a material's document only when the
material matched somebody's watchlist, because that is the heavy part and
there is no reason to hold a copy of their document library.
"""

from __future__ import annotations

import datetime
import io
import logging
import re
import time
import urllib.parse
from dataclasses import dataclass, field
from typing import Optional

import httpx

from src.ingestion.rss_fetcher import RawArticle, _certifi_verify
from src.search.normalization import search_blob, search_variants

logger = logging.getLogger(__name__)

ASSEMBLY_BASE_URL = "https://www.sobranie.mk"
ROUTING_PATH = "/Routing/MakePostRequest"
MATERIAL_PERMALINK = "/detali-na-materijal.nspx?param={material_id}"

#: The endpoint dispatches on these. Note the casing difference: the list call
#: sends `MethodName` and the detail call sends `methodName`. That is the
#: site's own inconsistency, not ours, and copying it is load-bearing.
LIST_METHOD_KEY = "MethodName"
LIST_METHOD = "GetAllMaterialsForPublicPortal"
DETAIL_METHOD_KEY = "methodName"
DETAIL_METHOD = "GetMaterialDetails"

#: Documents are not fetched from the URL the API gives. See
#: `AssemblyDocument.fetch_url` for why.
DOCUMENT_PROXY_PATH = "/preview"
DOCUMENT_METHOD = "GetDocumentContent"

LANGUAGE_MACEDONIAN = 1

#: `DocumentTypeId` 7 is "Целосен текст на материјалот" — the full text of the
#: material. The others are notifications and committee paperwork.
FULL_TEXT_DOCUMENT_TYPE_ID = 7

SOURCE_NAME = "Собрание на Република Северна Македонија"
SOURCE_TYPE = "government"
INGESTION_METHOD = "assembly"
PLATFORM = "sobranie"

USER_AGENT = (
    "NewsIntel/1.0 (media monitoring; cites and links to the source; "
    "does not train models on it)"
)

#: Shortened and urgent procedure mean parliament is moving fast, which is a
#: story in itself rather than a detail of process.
EXPEDITED_PROCEDURES = ("скратена", "итна")

_DOTNET_DATE = re.compile(r"/Date\((-?\d+)([+-]\d{4})?\)/")


class AssemblyFetchError(RuntimeError):
    """The register answered with something we will not guess the meaning of."""


@dataclass
class AssemblyDocument:
    """One file attached to a material."""

    document_id: str
    title: str
    url: str
    document_type_id: Optional[int] = None
    document_type_title: str = ""

    @property
    def is_full_text(self) -> bool:
        return self.document_type_id == FULL_TEXT_DOCUMENT_TYPE_ID

    def fetch_url(self, base_url: str = ASSEMBLY_BASE_URL) -> str:
        """Where the document can actually be got.

        `Url` in the API points at `sp.sobranie.mk`, which does not resolve
        from the public internet -- it is NXDOMAIN, an internal SharePoint
        host. The site reaches it through its own proxy, and so must we. The
        proxy also converts the file to PDF on the way out, so the `.doc` and
        `.docx` extensions in the API are about what parliament stores, not
        about what arrives here.
        """
        return (
            f"{base_url.rstrip('/')}{DOCUMENT_PROXY_PATH}"
            f"?id={self.document_id}"
            f"&url={urllib.parse.quote(self.url, safe='')}"
            f"&method={DOCUMENT_METHOD}"
        )


@dataclass
class AssemblyMaterial:
    """One item put before parliament, as the register describes it."""

    material_id: str
    title: str
    type_title: str = ""
    status: str = ""
    registration_number: str = ""
    registration_date: Optional[datetime.datetime] = None
    responsible_author: str = ""
    authors: list[str] = field(default_factory=list)
    proposer_type: str = ""
    responsible_committee: str = ""
    eu_compatible: bool = False
    procedure: str = ""
    institution: str = ""
    committees: list[str] = field(default_factory=list)
    documents: list[AssemblyDocument] = field(default_factory=list)
    full_text: str = ""

    @property
    def url(self) -> str:
        """The permalink. One GUID per material, so this is citable."""
        return ASSEMBLY_BASE_URL + MATERIAL_PERMALINK.format(material_id=self.material_id)

    @property
    def is_expedited(self) -> bool:
        lowered = (self.procedure or "").lower()
        return any(word in lowered for word in EXPEDITED_PROCEDURES)

    @property
    def byline(self) -> str:
        """Who put this before parliament, named.

        The responsible author leads because that is who answers for it, and
        the rest follow in the order the register gives them.
        """
        names = list(self.authors)
        if self.responsible_author and self.responsible_author in names:
            names.remove(self.responsible_author)
            names.insert(0, self.responsible_author)
        elif self.responsible_author:
            names.insert(0, self.responsible_author)
        if not names and self.proposer_type:
            return self.proposer_type
        return ", ".join(names)

    def citation(self) -> str:
        """The facts a reporter would have to write down anyway.

        Deliberately the stored body of the record: this is a citation, not a
        copy of parliament's document. The document text is added under it
        only when the material matched a watchlist.
        """
        lines = [f"{self.type_title}: {self.title}".strip(": ")]
        if self.status:
            lines.append(f"Статус: {self.status}")
        if self.procedure:
            lines.append(f"Постапка: {self.procedure}")
        if self.registration_number:
            lines.append(f"Архивски број: {self.registration_number}")
        if self.registration_date:
            lines.append(f"Датум на прием: {self.registration_date:%d.%m.%Y}")
        if self.proposer_type:
            lines.append(f"Предлагач: {self.proposer_type}")
        if self.byline:
            lines.append(f"Предлагачи: {self.byline}")
        if self.institution:
            lines.append(f"Институција: {self.institution}")
        committees = self.committees or ([self.responsible_committee] if self.responsible_committee else [])
        if committees:
            lines.append("Работни тела: " + ", ".join(committees))
        lines.append(f"Усогласено со ЕУ: {'да' if self.eu_compatible else 'не'}")
        return "\n".join(lines)


def parse_dotnet_date(value: Optional[str]) -> Optional[datetime.datetime]:
    """`/Date(1794567333000)/` to an aware UTC datetime.

    The gazette's own listing returns `/Date(-62135596800000)/` — year 0001,
    meaning the field was never filled. Parliament returns real epochs, but
    the same empty marker is cheap to guard against and a 1-year-AD timestamp
    sorting to the top of a feed is the kind of thing nobody notices until a
    client does.
    """
    if not value:
        return None
    match = _DOTNET_DATE.search(value)
    if not match:
        return None
    moment = datetime.datetime.fromtimestamp(
        int(match.group(1)) / 1000, tz=datetime.timezone.utc
    )
    if moment.year < 1900:
        return None
    return moment


def request_date(value: datetime.date | datetime.datetime | str | None) -> Optional[str]:
    """Format a date the way the register actually parses it.

    This is the trap in the whole module and it fails silently. The site's own
    UI shows dd.MM.yyyy, but sending `01.11.2026` to the endpoint returns 485
    items rather than the dozen filed since that date: the server reads a
    dotted date as MM.dd.yyyy, so it searched from 11 January. `12.11.2026`
    comes back empty, because it read December. ISO `yyyy-MM-dd` is parsed
    correctly, so ISO is the only format this module will send.
    """
    if value is None:
        return None
    if isinstance(value, str):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError(
                "The register misreads dotted dates as MM.dd.yyyy and gives "
                f"wrong results without failing; pass ISO yyyy-MM-dd, not {value!r}"
            )
        return value
    return value.strftime("%Y-%m-%d")


def pdf_text(payload: bytes) -> str:
    """Text out of what the document proxy returns.

    The proxy converts parliament's Word files to PDF, and because they were
    born as Word they carry a real text layer -- unlike the gazette's free
    chronological registers, which are scans and would need OCR. That
    difference is most of the reason this source is cheaper to build than the
    paid one.
    """
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(payload))
        text = "\n\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as error:  # pypdf raises a family of its own errors
        raise AssemblyFetchError(f"could not read the document as PDF: {error}") from error

    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


class AssemblyFetcher:
    """Reads the Assembly's materials register."""

    def __init__(
        self,
        http_client: Optional[httpx.Client] = None,
        delay_seconds: float = 1.5,
        base_url: str = ASSEMBLY_BASE_URL,
        language_id: int = LANGUAGE_MACEDONIAN,
        page_size: int = 15,
    ):
        self.base_url = base_url.rstrip("/")
        self.source_name = SOURCE_NAME
        self.source_reliability = 1.0
        self.language_id = language_id
        self.page_size = page_size
        self.delay = delay_seconds
        self.client = http_client or httpx.Client(
            timeout=30.0,
            follow_redirects=True,
            verify=_certifi_verify(),
            headers={"User-Agent": USER_AGENT},
        )

    @classmethod
    def from_config(cls, country_config: dict, **overrides) -> "AssemblyFetcher":
        """Build from the `assembly:` block of a country config.

        Keeps the source's name, URL and reliability declared in config
        beside every other source, rather than buried as constants here.
        """
        block = country_config.get("assembly") or {}
        settings = {
            "base_url": block.get("url", ASSEMBLY_BASE_URL),
            "language_id": block.get("language_id", LANGUAGE_MACEDONIAN),
            "page_size": block.get("page_size", 15),
            "delay_seconds": block.get("delay_seconds", 1.5),
        }
        settings.update(overrides)
        fetcher = cls(**settings)
        fetcher.source_name = block.get("name", SOURCE_NAME)
        fetcher.source_reliability = block.get("reliability_score", 1.0)
        return fetcher

    # -- the two calls the site makes -------------------------------------

    def _post(self, payload: dict) -> dict:
        response = self.client.post(
            self.base_url + ROUTING_PATH,
            json=payload,
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        response.raise_for_status()
        try:
            return response.json()
        except ValueError as error:
            raise AssemblyFetchError(
                f"register did not answer with JSON: {response.text[:200]!r}"
            ) from error

    def _list_payload(self, page: int, date_from: Optional[str]) -> dict:
        """Every field the site sends, including the nulls.

        Kept complete on purpose. The endpoint is undocumented, so a payload
        that merely happens to work today is not the same as the one the site
        itself sends, and the difference is what breaks quietly later.
        """
        return {
            LIST_METHOD_KEY: LIST_METHOD,
            "LanguageId": self.language_id,
            "ItemsPerPage": self.page_size,
            "CurrentPage": page,
            "SearchText": "",
            "AuthorText": "",
            "ActNumber": "",
            "StatusGroupId": None,
            "MaterialTypeId": None,
            "ResponsibleCommitteeId": None,
            "CoReportingCommittees": None,
            "OpinionCommittees": None,
            "RegistrationNumber": None,
            "EUCompatible": None,
            "DateFrom": date_from,
            "DateTo": None,
            "ProcedureTypeId": None,
            "InitiatorTypeId": None,
            "StructureId": None,
        }

    def _detail_payload(self, material_id: str) -> dict:
        return {
            DETAIL_METHOD_KEY: DETAIL_METHOD,
            "MaterialId": material_id,
            "LanguageId": self.language_id,
            "AmendmentsPage": 1,
            "AmendmentsRows": 5,
        }

    # -- reading ----------------------------------------------------------

    def fetch_materials(
        self,
        since: datetime.date | datetime.datetime | str | None = None,
        max_items: int = 100,
    ) -> list[AssemblyMaterial]:
        """Materials filed on or after `since`, newest first."""
        date_from = request_date(since)
        materials: list[AssemblyMaterial] = []
        page = 1
        total = None

        while len(materials) < max_items:
            body = self._post(self._list_payload(page, date_from))
            items = body.get("Items") or []
            if total is None:
                total = body.get("TotalItems") or 0
                logger.info(
                    "assembly register: %s items since %s", total, date_from or "the beginning"
                )
            if not items:
                break
            for item in items:
                materials.append(self._material_from_list_item(item))
                if len(materials) >= max_items:
                    break
            if total is not None and page * self.page_size >= total:
                break
            page += 1
            if self.delay:
                time.sleep(self.delay)

        return materials

    def fetch_detail(self, material: AssemblyMaterial) -> AssemblyMaterial:
        """Fill in procedure, committees and the document list."""
        body = self._post(self._detail_payload(material.material_id))
        material.procedure = body.get("ProcedureTypeTitle") or material.procedure
        material.institution = body.get("Institution") or ""
        material.committees = [
            committee.get("Name", "")
            for committee in (body.get("Committees") or [])
            if committee.get("Name")
        ]
        material.documents = [
            AssemblyDocument(
                document_id=document.get("Id", ""),
                title=document.get("Title", ""),
                url=document.get("Url", ""),
                document_type_id=document.get("DocumentTypeId"),
                document_type_title=document.get("DocumentTypeTitle", ""),
            )
            for document in (body.get("Documents") or [])
            if document.get("Url")
        ]
        if body.get("Authors"):
            material.authors = _names(body["Authors"]) or material.authors
        return material

    def fetch_full_text(self, material: AssemblyMaterial) -> str:
        """The material's own text, for materials worth having it for.

        Called only for materials that matched a watchlist -- the register
        entry is small and we take all of those, but there is no reason to
        hold a copy of parliament's whole document library.

        Returns "" when the material has no full-text document attached,
        which happens while an item is still only a notice.
        """
        for document in material.documents:
            if not document.is_full_text:
                continue
            response = self.client.get(document.fetch_url(self.base_url))
            response.raise_for_status()
            if self.delay:
                time.sleep(self.delay)
            material.full_text = pdf_text(response.content)
            return material.full_text
        return ""

    # -- shaping ----------------------------------------------------------

    @staticmethod
    def _material_from_list_item(item: dict) -> AssemblyMaterial:
        return AssemblyMaterial(
            material_id=item.get("Id", ""),
            title=(item.get("Title") or "").strip(),
            type_title=item.get("TypeTitle") or "",
            status=item.get("StatusGroupTitle") or "",
            registration_number=item.get("RegistrationNumber") or "",
            registration_date=parse_dotnet_date(item.get("RegistrationDate")),
            responsible_author=(item.get("ResponsibleAuthor") or "").strip(),
            authors=_names(item.get("Authors") or []),
            proposer_type=item.get("ProposerTypeTitle") or "",
            responsible_committee=item.get("ResponsibleCommittee") or "",
            eu_compatible=bool(item.get("EUCompatible")),
        )

    def to_raw_article(self, material: AssemblyMaterial) -> RawArticle:
        """A register entry in the shape the rest of the pipeline reads.

        `platform`/`external_id` carry the GUID so re-running the fetcher
        recognises a material it already has, the same way the Facebook
        fetcher keys on a post id.
        """
        content = material.citation()
        if material.full_text:
            content = f"{content}\n\n{material.full_text}"
        return RawArticle(
            url=material.url,
            title=material.title,
            content=content,
            author=material.byline or None,
            published_at=material.registration_date,
            language="mk",
            source_name=self.source_name,
            source_url=self.base_url,
            source_country_code="mk",
            source_type=SOURCE_TYPE,
            source_reliability_score=self.source_reliability,
            source_political_leaning="unknown",
            ingestion_method=INGESTION_METHOD,
            platform=PLATFORM,
            external_id=material.material_id,
        )

    def close(self):
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def _names(authors: list[dict]) -> list[str]:
    """`FirstName`/`LastName` pairs to names, in order, without repeats.

    The register sometimes puts a whole name in `FirstName` and leaves
    `LastName` empty — a minister arrives that way — so this joins whatever
    is there rather than assuming both halves.
    """
    names = []
    for author in authors:
        name = " ".join(
            part for part in (author.get("FirstName"), author.get("LastName")) if part
        ).strip()
        if name and name not in names:
            names.append(name)
    return names


def matching_terms(material: AssemblyMaterial, terms: list[str]) -> list[str]:
    """Which watchlist terms this material answers to.

    Uses the same Cyrillic/Latin variant matching as the rest of the product,
    because a client may have written "Mickoski" where parliament writes
    "Мицкоски", and a register entry that only matches in one alphabet is a
    match we would otherwise miss.

    Deliberately searches the citation rather than the document text: the
    point is to decide whether the document is worth fetching at all.
    """
    haystack = search_blob(material.title, material.citation())
    found = []
    for term in terms:
        if not term:
            continue
        if any(variant in haystack for variant in search_variants(term)):
            found.append(term)
    return found
