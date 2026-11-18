"""The Assembly's open data portal: sitting MPs and parliamentary questions.

`opendata.sobranie.mk` is a CKAN instance published by the Assembly. Two of
its thirty datasets matter to this product and both were updated on the day
they were checked, so this is a live feed rather than an archive:

- `pratenici-2024-2028` — the 120 sitting MPs, with party and constituency.
- `pratenicki-prasanja-2024-2028` — 915 parliamentary questions, each with
  the MP who asked and the minister or institution it was put to.

**Why this does not call the CKAN API.** The portal's robots.txt says
`Disallow: /api/` with `Crawl-Delay: 10`. That is CKAN's stock file and sits
oddly on a portal whose purpose is reuse, but it is what the site serves, so
this module discovers a dataset's download URL by reading the dataset's own
HTML page — which is not disallowed — and then fetches the resource file.
Ten seconds between requests, as asked.

**What this module will not do.** The questions dataset has a `ShortAnswer`
field. It contains no answers. Of the 796 questions marked answered, 784 hold
a copy of the question text and the other 12 hold the string "Одговор на
пратеничко прашање", which is a document title. Storing that field as a
minister's reply would have this product attribute an MP's own question to
the minister as their answer — a fabricated attribution, in the feature whose
job is attribution. `ShortAnswer` is therefore never read. Whether a question
was answered is recorded from `Status`, which is reliable; the text of the
answer is simply not published here, and we say so rather than inventing it.

**On personal data.** The MP dataset also carries each member's date of birth
and personal email. Neither is needed to monitor what a politician does in
office, so neither is read. Name, party and constituency are the public facts
about a public role, and that is all this takes.
"""

from __future__ import annotations

import datetime
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Optional

import httpx

from src.ingestion.assembly_fetcher import (
    ASSEMBLY_BASE_URL,
    INGESTION_METHOD,
    SOURCE_NAME,
    SOURCE_TYPE,
    USER_AGENT,
    AssemblyFetchError,
    parse_dotnet_date,
)
from src.ingestion.rss_fetcher import RawArticle, _certifi_verify
from src.processing.entity_registry import canonicalize, name_tokens
from src.search.normalization import cyrillic_to_latin

logger = logging.getLogger(__name__)

OPEN_DATA_BASE_URL = "https://opendata.sobranie.mk"
MEMBERS_DATASET = "pratenici-2024-2028"
QUESTIONS_DATASET = "pratenicki-prasanja-2024-2028"

#: Straight from their robots.txt. Not a guess and not negotiable downward.
CRAWL_DELAY_SECONDS = 10.0

#: The portal disallows this path for every user agent. Nothing in this
#: module may construct a URL containing it; a test enforces that.
DISALLOWED_PATH = "/api/"

PLATFORM_QUESTIONS = "sobranie_question"

#: Statuses seen in the questions dataset. "Одговорено" and "Писмен одговор"
#: both mean an answer exists somewhere -- just not in this file.
ANSWERED_STATUSES = ("одговорено", "писмен одговор")

#: `Article.title` is String(500). Questions run long, and a title that is
#: cut mid-word in the interface is worse than one that says where it stops.
TITLE_LIMIT = 300

# Surnames that are also ordinary Macedonian words, which cannot be offered as
# an alias at all. "Села" is a sitting MP's surname and also the plural of
# "село", village: run over the legal corpus it matched ten times, and all ten
# meant villages. A guard requiring the full name elsewhere in the piece does
# not save it, because an article about Зиадин Села may well also be about
# villages. The list is short because the test that found it is narrow; it
# grows when a corpus shows another one.
# Held in the folded form `_ambiguity_key` produces, so that withholding
# "Села" withholds "Sela" with it rather than letting the transliteration
# back in through the other alphabet.
SURNAMES_THAT_ARE_ALSO_WORDS = frozenset({"sela"})

_DOWNLOAD_LINK = re.compile(
    r'href=["\'](?P<url>[^"\']*/download/[^"\']+)["\']', re.IGNORECASE
)


@dataclass
class MemberOfParliament:
    """A sitting MP, in the facts that bear on their public role.

    Date of birth and personal email are in the source and are deliberately
    not carried here. See the module docstring.
    """

    user_id: str
    full_name: str
    party: str = ""
    constituency: str = ""

    @property
    def surname(self) -> str:
        parts = self.full_name.split()
        return parts[-1] if parts else ""

    def registry_aliases(self) -> list[str]:
        """The alias forms the entity registry keeps for a person.

        Matching the hand-written entries: the surname alone, the full name
        transliterated, and the transliterated surname. Coverage is checked
        against the curated registry rather than invented -- every existing
        person entry has exactly this shape.
        """
        latin_full = _title_case(cyrillic_to_latin(self.full_name))
        latin_surname = _title_case(cyrillic_to_latin(self.surname))
        aliases = [self.surname, latin_full, latin_surname]
        return [
            alias for index, alias in enumerate(aliases)
            if alias and alias != self.full_name and alias not in aliases[:index]
        ]


@dataclass
class ParliamentaryQuestion:
    """One question an MP put to a minister or institution.

    There is no answer field on this class, on purpose. The source's
    `ShortAnswer` holds a copy of the question, not a reply.
    """

    question_id: str
    from_mp: str
    question: str
    to_user: str = ""
    to_institution: str = ""
    status: str = ""
    sitting_date: Optional[datetime.datetime] = None
    sitting_number: Optional[int] = None

    @property
    def was_answered(self) -> bool:
        return (self.status or "").strip().lower() in ANSWERED_STATUSES

    @property
    def addressee(self) -> str:
        return self.to_user or self.to_institution or "неименуван адресат"

    def headline(self) -> str:
        """The question itself, not a description of it.

        This was "Пратеничко прашање од {MP} до {addressee}", which reads as
        a filing label and is identical for every question the same MP puts
        to the same minister. Two costs, one of them invisible: a list of
        questions showed the same line over and over instead of showing what
        was asked, and the pipeline's same-source fuzzy title check treated
        hundreds of distinct questions as repeats of each other -- a first
        run of 915 stored 459, and a second run stored 161 more, because the
        check only looks at a window of recent articles.

        The question text is distinct, and it is the thing worth reading.
        """
        text = " ".join((self.question or "").split())
        if not text:
            return f"Пратеничко прашање од {self.from_mp} до {self.addressee}"
        if len(text) > TITLE_LIMIT:
            text = text[:TITLE_LIMIT].rsplit(" ", 1)[0] + "…"
        return text

    def record(self) -> str:
        """What we can honestly say about this question.

        Notice what is absent: any claim about what the answer said. The
        status line states that an answer exists and that its text is not in
        this dataset, which is the whole truth available here.
        """
        lines = [f"Пратеничко прашање од {self.from_mp} до {self.addressee}."]
        lines.append("")
        lines.append(self.question.strip())
        lines.append("")
        lines.append(f"Поставил: {self.from_mp}")
        lines.append(f"Поставено до: {self.addressee}")
        if self.to_institution and self.to_institution != self.addressee:
            lines.append(f"Институција: {self.to_institution}")
        if self.status:
            lines.append(f"Статус: {self.status}")
        if self.was_answered:
            lines.append(
                "Одговорот е евидентиран, но неговиот текст не е објавен во "
                "овој податочен сет."
            )
        if self.sitting_date:
            lines.append(f"Седница: {self.sitting_date:%d.%m.%Y}")
        if self.sitting_number:
            lines.append(f"Број на седница: {self.sitting_number}")
        return "\n".join(lines)


class AssemblyOpenDataFetcher:
    """Reads published dataset files from the Assembly's CKAN portal."""

    def __init__(
        self,
        http_client: Optional[httpx.Client] = None,
        base_url: str = OPEN_DATA_BASE_URL,
        delay_seconds: float = CRAWL_DELAY_SECONDS,
    ):
        self.base_url = base_url.rstrip("/")
        self.delay = delay_seconds
        self.members_dataset = MEMBERS_DATASET
        self.questions_dataset = QUESTIONS_DATASET
        self.client = http_client or httpx.Client(
            timeout=60.0,
            follow_redirects=True,
            verify=_certifi_verify(),
            headers={"User-Agent": USER_AGENT},
        )

    @classmethod
    def from_config(cls, country_config: dict, **overrides) -> "AssemblyOpenDataFetcher":
        """Build from the `assembly.open_data` block of a country config."""
        block = (country_config.get("assembly") or {}).get("open_data") or {}
        settings = {
            "base_url": block.get("url", OPEN_DATA_BASE_URL),
            "delay_seconds": block.get("crawl_delay_seconds", CRAWL_DELAY_SECONDS),
        }
        settings.update(overrides)
        fetcher = cls(**settings)
        fetcher.members_dataset = block.get("members_dataset", MEMBERS_DATASET)
        fetcher.questions_dataset = block.get("questions_dataset", QUESTIONS_DATASET)
        return fetcher

    def _wait(self):
        if self.delay:
            time.sleep(self.delay)

    def resource_url(self, dataset_slug: str) -> str:
        """Find a dataset's download link from its own page.

        The CKAN API would answer this in one call, and the API is the path
        their robots.txt disallows. The dataset page is not disallowed and
        carries the same link.
        """
        page = self.client.get(f"{self.base_url}/dataset/{dataset_slug}")
        page.raise_for_status()
        match = _DOWNLOAD_LINK.search(page.text)
        if not match:
            raise AssemblyFetchError(
                f"no download link on the page for dataset {dataset_slug!r}; "
                "the portal's layout may have changed"
            )
        url = match.group("url")
        if url.startswith("/"):
            url = self.base_url + url
        return url

    def fetch_dataset(self, dataset_slug: str) -> list[dict]:
        """The dataset's rows, as published."""
        url = self.resource_url(dataset_slug)
        self._wait()
        response = self.client.get(url)
        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as error:
            raise AssemblyFetchError(
                f"dataset {dataset_slug!r} did not parse as JSON"
            ) from error
        if not isinstance(payload, list):
            raise AssemblyFetchError(
                f"dataset {dataset_slug!r} was {type(payload).__name__}, expected a list"
            )
        logger.info("assembly open data: %s rows from %s", len(payload), dataset_slug)
        return payload

    def fetch_members(self, dataset_slug: str | None = None) -> list[MemberOfParliament]:
        return [parse_member(row) for row in self.fetch_dataset(dataset_slug or self.members_dataset)]

    def fetch_questions(
        self, dataset_slug: str | None = None
    ) -> list[ParliamentaryQuestion]:
        return [
            parse_question(row)
            for row in self.fetch_dataset(dataset_slug or self.questions_dataset)
        ]

    def to_raw_article(self, question: ParliamentaryQuestion) -> RawArticle:
        """A question in the shape the rest of the pipeline reads.

        `published_at` stays None when the dataset carries no sitting date,
        which it does not for 289 of 915 questions. An invented date would
        put the question in a coverage window it does not belong to.
        """
        return RawArticle(
            # A query parameter, not a fragment. `normalize_url` strips
            # fragments before deduplication, so an id carried in one makes
            # every question collapse onto the same URL -- a first run of
            # 915 questions reported "1 new, 914 already held" and looked
            # like it had worked.
            url=(
                f"{ASSEMBLY_BASE_URL}/pratenicki-prasanja.nspx"
                f"?question={question.question_id}"
            ),
            title=question.headline(),
            content=question.record(),
            author=question.from_mp or None,
            published_at=question.sitting_date,
            language="mk",
            source_name=SOURCE_NAME,
            source_url=ASSEMBLY_BASE_URL,
            source_country_code="mk",
            source_type=SOURCE_TYPE,
            source_reliability_score=1.0,
            ingestion_method=INGESTION_METHOD,
            platform=PLATFORM_QUESTIONS,
            external_id=question.question_id,
        )

    def close(self):
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def parse_member(row: dict) -> MemberOfParliament:
    return MemberOfParliament(
        user_id=row.get("UserId", ""),
        full_name=(row.get("FullName") or "").strip(),
        party=(row.get("PoliticalPartyTitle") or "").strip(),
        constituency=str(row.get("Constituency") or "").strip(),
    )


def parse_question(row: dict) -> ParliamentaryQuestion:
    """Read a question row.

    `ShortAnswer` is in the row and is not read. See the module docstring for
    what is actually in it.
    """
    number = row.get("SittingNumber")
    return ParliamentaryQuestion(
        question_id=row.get("Id", ""),
        from_mp=(row.get("FromMP") or "").strip(),
        question=(row.get("ShortQuestion") or "").strip(),
        to_user=(row.get("ToUser") or "").strip(),
        to_institution=(row.get("ToInstitution") or "").strip(),
        status=(row.get("Status") or "").strip(),
        sitting_date=parse_dotnet_date(row.get("SittingDate")),
        sitting_number=int(number) if isinstance(number, (int, str)) and str(number).isdigit() else None,
    )


def _title_case(value: str) -> str:
    """`ljupcho nikolovski` to `Ljupcho Nikolovski`.

    The transliteration helper lowercases, and the registry's hand-written
    Latin aliases are written as names.
    """
    return " ".join(part.capitalize() for part in (value or "").split())


def _ambiguity_key(value: str) -> str:
    """One key for a name however it is spelled.

    The registry's own validator keys on a casefolded form, which treats
    "Милевски" and "Milevski" as different strings and so does not object to
    the same surname being given to two people in two scripts. The product
    searches across scripts, though, so that arrangement resolves one surname
    to a different politician depending on the alphabet the query was typed
    in. Folding to Latin collapses both onto one identity before deciding
    whether a surname is free.
    """
    folded = cyrillic_to_latin(canonicalize(value))
    return folded or canonicalize(value)


def alias_surface(alias: str | dict) -> str:
    """The text of an alias, whether it is bare or carries a guard."""
    return alias if isinstance(alias, str) else str(alias.get("value", ""))


def registry_proposals(
    members: list[MemberOfParliament], existing_entities: list[dict]
) -> list[dict]:
    """Registry entries for MPs the registry does not have.

    The interesting part is what gets left out. A bare surname is the most
    useful alias a person entry can have -- the press writes "Мицкоски", not
    the full name -- but it only works while it points at one person. Add 120
    MPs at once and it stops: "Џафери" becomes three sitting members, and
    "Спасовски" and "Милевски" two each.

    An ambiguous alias is worse than a missing one, because it silently
    attributes one politician's coverage to another. So a bare surname is
    offered only when it is unique across everything the registry will hold
    afterwards, and otherwise the person is proposed with their full names
    alone. The registry's own validator rejects the collisions; this is how
    they stop being produced in the first place.

    Uniqueness inside the registry is not enough on its own. The registry
    holds 192 names; the country holds everybody else, and the press writes
    about them. Measured against the legal corpus, 18 of 108 bare surnames
    generated for sitting MPs already belonged to a different real person --
    Киро Цеков, not Миле Цеков; Атанас Попов, not Сергеј Попов -- and a law
    barely names anyone. So a partial name is never offered bare. It is
    offered guarded: it may fire only in a document that also carries the
    person's full name, which is how a newsroom writes one anyway, full name
    on first mention and the surname after it.
    """
    taken: dict[str, set[str]] = {}

    def claim(value: str, owner: str):
        key = _ambiguity_key(value)
        if key:
            taken.setdefault(key, set()).add(owner)

    for entry in existing_entities:
        name = str(entry.get("name", "")).strip()
        if not name:
            continue
        claim(name, name)
        for alias in entry.get("aliases") or []:
            claim(alias if isinstance(alias, str) else alias.get("value", ""), name)

    # Count the incoming members too, so two new MPs sharing a surname rule
    # each other out rather than the first one winning by arriving first.
    for member in members:
        if member.full_name:
            claim(member.full_name, member.full_name)
            claim(member.surname, member.full_name)
            claim(_title_case(cyrillic_to_latin(member.surname)), member.full_name)

    existing_names = {
        canonicalize(str(entry.get("name", ""))) for entry in existing_entities
    }
    existing_aliases = {
        canonicalize(alias if isinstance(alias, str) else alias.get("value", ""))
        for entry in existing_entities
        for alias in (entry.get("aliases") or [])
    }

    proposals = []
    for member in members:
        if not member.full_name:
            continue
        key = canonicalize(member.full_name)
        if key in existing_names or key in existing_aliases:
            continue

        full_forms = [member.full_name, _title_case(cyrillic_to_latin(member.full_name))]
        full_token_count = len(name_tokens(member.full_name))

        aliases: list[str | dict] = []
        dropped: dict[str, str] = {}
        for candidate in member.registry_aliases():
            owners = taken.get(_ambiguity_key(candidate), set())
            if len(owners) > 1:
                dropped[candidate] = "shared with " + ", ".join(
                    sorted(owners - {member.full_name})
                )
                continue  # it would point at both people
            if _ambiguity_key(candidate) in SURNAMES_THAT_ARE_ALSO_WORDS:
                dropped[candidate] = "an ordinary Macedonian word"
                continue  # no guard makes an ordinary word safe
            if len(name_tokens(candidate)) < full_token_count:
                aliases.append({
                    "value": candidate,
                    "requires_any_in_document": list(dict.fromkeys(full_forms)),
                })
            else:
                aliases.append(candidate)

        proposals.append({
            "name": member.full_name,
            "type": "person",
            "aliases": aliases,
            "_party": member.party,
            "_dropped": dropped,
        })
    return proposals
