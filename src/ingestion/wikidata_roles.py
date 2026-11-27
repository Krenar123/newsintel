"""Who held which office in North Macedonia, from Wikidata.

The product could say that a name appears in coverage and not that the
person was the minister responsible for the thing being alleged. "Who
worked there", "the accuser was himself minister there in 2021" and
"what happened at this ministry in 2022" are all one join away once
offices are stored, and they were unanswerable without this
(docs/PRODUCT_DIRECTION.md section 3a).

Wikidata is the backbone because it is CC0, it carries `position held`
(P39) with start and end qualifiers, and it covers ministers, mayors
and party leaders rather than only MPs, which is where the Assembly's
own open data stops.

Two things about the source that shape this module
--------------------------------------------------
**Most statements have no dates.** Wikidata records that somebody held
an office far more often than when. An undated row is a true statement
about the office and useless for a question about a year, so it is
stored and `EntityRole.covers_year` refuses it. Nothing here guesses a
date.

**The query service is not always up.** On 28 November 2026 it was in
an active outage. One probe of this exact query succeeded and returned
real statements -- Артан Груби as an MP from 2016-12-30 to 2020-08-04,
Јетон Шаќири as education minister from 2022-01-16 -- and every
request after it was refused with 429 and "one request per minute",
including six spaced a minute apart. So: one query per run, a refusal
is reported rather than swallowed, and a run that cannot fetch writes
nothing at all. A half-imported office table is worse than an empty
one, because the gaps look like facts.
"""

from __future__ import annotations

import dataclasses
import datetime
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Iterator, Optional

import structlog

logger = structlog.get_logger()

ENDPOINT = "https://query.wikidata.org/sparql"

#: North Macedonia. Positions are selected by the jurisdiction they
#: apply to (P1001) rather than by the office-holder's citizenship: a
#: Macedonian who was a commissioner in Brussels did not hold a
#: Macedonian office, and the product is about Macedonian institutions.
JURISDICTION = "Q221"

USER_AGENT = (
    "NewsIntel/1.0 (media monitoring; cites and links to the source; "
    "does not train models on it)"
)

#: Wikidata asks for one request a minute while the service is
#: degraded, and said so in the body of a 429. Honoured rather than
#: retried around.
MIN_SECONDS_BETWEEN_REQUESTS = 60

QUERY = """
SELECT ?person ?personLabel ?position ?positionLabel ?start ?end ?statement WHERE {
  ?person p:P39 ?statement .
  ?statement ps:P39 ?position .
  ?position wdt:P1001 wd:%(jurisdiction)s .
  OPTIONAL { ?statement pq:P580 ?start }
  OPTIONAL { ?statement pq:P582 ?end }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "mk,en". }
}
LIMIT %(limit)d
"""


def _error_detail(error: "urllib.error.HTTPError") -> str:
    """The sentence Wikidata sent, without its error page.

    A 429 from the query service carries the reason in plain text; a
    gateway in front of it answers with a full HTML page, and printing
    that at an operator buries the one line they need.
    """
    try:
        body = error.read().decode("utf-8", "replace").strip()
    except Exception:  # pragma: no cover - the body is a courtesy
        return ""
    if body[:200].lstrip().lower().startswith(("<!doctype", "<html")):
        return "the service returned an error page rather than a reason"
    return " ".join(body.split())[:200]


class WikidataUnavailable(RuntimeError):
    """The service refused or failed.

    Its own class because it is not the same answer as "there is no
    such office": an importer that cannot reach the source must leave
    the table exactly as it found it, and a caller cannot tell the
    difference from an empty list.
    """


@dataclasses.dataclass(frozen=True)
class RoleStatement:
    """One `position held` statement, as Wikidata records it."""

    person_qid: str
    person_name: str
    position_qid: str
    position_name: str
    started_on: Optional[datetime.date]
    ended_on: Optional[datetime.date]
    statement_id: str

    @property
    def person_url(self) -> str:
        return f"https://www.wikidata.org/wiki/{self.person_qid}"

    @property
    def is_dated(self) -> bool:
        return self.started_on is not None


def _qid(uri: str) -> str:
    return (uri or "").rsplit("/", 1)[-1]


def _date(value: Optional[str]) -> Optional[datetime.date]:
    """A Wikidata time literal as a date, or nothing.

    Wikidata writes unknown parts as zero -- "2021-00-00T00:00:00Z"
    means "some time in 2021" -- so the month and day are clamped up
    to the first of the year rather than rejected. A year is enough to
    answer a question about a year, which is the only question this
    table is asked.
    """
    if not value:
        return None
    text = value.split("T", 1)[0].lstrip("+")
    parts = text.split("-")
    if len(parts) < 3:
        return None
    try:
        year = int(parts[0])
        # Zero means "unknown", not "December": raise it to the first
        # of the period rather than capping it, which an earlier
        # version did and turned 30 December into the 28th.
        month = int(parts[1]) or 1
        day = int(parts[2]) or 1
        return datetime.date(year, month, day)
    except (TypeError, ValueError):
        try:
            return datetime.date(int(parts[0]), 1, 1)
        except (TypeError, ValueError):
            return None


def parse(payload: dict[str, Any]) -> list[RoleStatement]:
    """Turn a SPARQL JSON result into statements.

    Split from the fetch so the shape can be tested against a recorded
    response without going near the network.
    """
    statements: list[RoleStatement] = []
    for row in (payload.get("results") or {}).get("bindings") or []:
        person_qid = _qid(row.get("person", {}).get("value", ""))
        position_qid = _qid(row.get("position", {}).get("value", ""))
        statement_id = _qid(row.get("statement", {}).get("value", ""))
        person_name = (row.get("personLabel") or {}).get("value", "").strip()
        position_name = (row.get("positionLabel") or {}).get("value", "").strip()
        if not person_qid or not position_qid or not person_name:
            continue
        # A label that is just the QID means Wikidata has no name in
        # Macedonian or English. Storing "Q12345 was a minister" helps
        # nobody and cannot be matched to the registry.
        if person_name == person_qid or position_name == position_qid:
            continue
        statements.append(RoleStatement(
            person_qid=person_qid,
            person_name=person_name,
            position_qid=position_qid,
            position_name=position_name,
            started_on=_date((row.get("start") or {}).get("value")),
            ended_on=_date((row.get("end") or {}).get("value")),
            statement_id=statement_id or f"{person_qid}-{position_qid}",
        ))
    return statements


class WikidataRoleFetcher:
    """One query, one run."""

    def __init__(
        self,
        *,
        endpoint: str = ENDPOINT,
        jurisdiction: str = JURISDICTION,
        opener: Optional[Any] = None,
        timeout: float = 120.0,
    ):
        self.endpoint = endpoint
        self.jurisdiction = jurisdiction
        self.timeout = timeout
        self._opener = opener or urllib.request.urlopen

    def query(self, limit: int = 5000) -> str:
        return QUERY % {"jurisdiction": self.jurisdiction, "limit": limit}

    def fetch(self, limit: int = 5000) -> list[RoleStatement]:
        """Every office statement for this jurisdiction, in one request."""
        url = self.endpoint + "?" + urllib.parse.urlencode({
            "query": self.query(limit), "format": "json",
        })
        request = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/sparql-results+json",
        })
        try:
            with self._opener(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = _error_detail(error)
            if error.code == 429:
                raise WikidataUnavailable(
                    "Wikidata is rate-limiting this client "
                    f"({detail or 'no detail given'}). It asks for one request "
                    f"every {MIN_SECONDS_BETWEEN_REQUESTS}s while the query "
                    "service is degraded. Nothing was imported."
                ) from error
            raise WikidataUnavailable(
                f"Wikidata answered {error.code}. {detail}"
            ) from error
        except Exception as error:
            raise WikidataUnavailable(
                f"Could not reach Wikidata: {type(error).__name__}: {error}"
            ) from error

        statements = parse(payload)
        logger.info(
            "wikidata_roles_fetched",
            statements=len(statements),
            dated=sum(1 for item in statements if item.is_dated),
        )
        return statements
