"""Finding the articles that bear on an allegation, and quoting them.

The library matched whole documents with ILIKE over a title and a
summary, which can say "the Criminal Code is relevant" and nothing
more. That is not usable in a public response. What a spokesperson
needs is the article, its number, and its exact words, because the
strength of a legal line in public comes entirely from being able to
read it out and have it be right.

Two things this will not do.

It does not decide that an article applies. Matching language is not
legal reasoning: "corruption" appearing in an article and in a news
story is a reason to show a lawyer that article, not a finding that
the law covers the conduct. Every result says which it is.

It does not quote an article that was not in force. Macedonian law is
amended often, and a repealed article read out as current is
confidently wrong in public -- the exact failure this product exists
to prevent. Retrieval is always relative to a date, defaulting to now,
and an article outside its window is excluded rather than ranked
lower.
"""

import datetime
from typing import Iterable, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from src.clock import utc_now
from src.models.database import LegalArticle, LegalSourceStatus
from src.search.normalization import search_variants

ARTICLE_LIMIT = 6

# How many distinct terms reach one query.
TERM_LIMIT = 24

# Counsel has signed these off; anything else is shown as unverified.
SIGNED_OFF = (LegalSourceStatus.OFFICIAL, LegalSourceStatus.LAWYER_VERIFIED)


def _in_force(query, at: datetime.datetime):
    """Only articles whose window contains the date."""
    return query.filter(
        or_(LegalArticle.in_force_from == None, LegalArticle.in_force_from <= at),
        or_(LegalArticle.in_force_to == None, LegalArticle.in_force_to >= at),
    )


def find_articles(
    db: Session,
    terms: Iterable[str],
    at: Optional[datetime.datetime] = None,
    language: Optional[str] = None,
    limit: int = ARTICLE_LIMIT,
) -> list[LegalArticle]:
    """Articles whose stored text matches any term and were in force.

    Terms are expanded through the same Cyrillic/Latin normalizer the
    rest of search uses, so a Macedonian statute is reachable from a
    Latin query and the other way round.
    """
    at = at or utc_now()
    # Budget in terms, not patterns: each term expands to several
    # script variants, so a pattern cap silently spends itself on the
    # first two or three terms.
    patterns = []
    for term in list(dict.fromkeys(terms))[:TERM_LIMIT]:
        for variant in search_variants(term):
            if len(variant) >= 4:
                patterns.append(f"%{variant}%")
    patterns = list(dict.fromkeys(patterns))
    if not patterns:
        return []

    query = db.query(LegalArticle)
    if language:
        query = query.filter(LegalArticle.language == language)
    query = _in_force(query, at)
    query = query.filter(or_(*[
        or_(
            LegalArticle.search_text.ilike(pattern),
            LegalArticle.heading.ilike(pattern),
        )
        for pattern in patterns
    ]))
    # Signed-off articles first: if counsel has confirmed one, that is
    # the one to put in front of a spokesperson.
    return (
        query.order_by(
            # Text that reflects its amendments first, then counsel's.
            (LegalArticle.text_version == "consolidated").desc(),
            LegalArticle.source_status.in_(SIGNED_OFF).desc(),
            LegalArticle.article_number.asc(),
        )
        .limit(limit)
        .all()
    )


def _usage(article: LegalArticle) -> str:
    """What a spokesperson may safely do with this article."""
    # The loudest caveat first: text as first enacted, with amendments
    # known to exist and not applied, is the one that reads fluent and
    # is wrong. It outranks whether counsel has seen it.
    # later_amendments counts only acts that postdate this text, so a
    # superseded consolidation warns too.
    if article.later_amendments or 0:
        version = "Consolidated text" if article.text_version == "consolidated" else "Text as first enacted"
        return (
            f"{version} from {article.in_force_from.date().isoformat() if article.in_force_from else 'an unknown date'}. "
            f"{article.later_amendments} amending act(s) came after it and are not "
            "reflected here, so do not read it out as the current wording."
        )
    if article.source_status in SIGNED_OFF:
        return (
            "Counsel-reviewed text. It may be quoted as what the law says. Whether it "
            "applies to this conduct is still a legal conclusion, not a stored fact."
        )
    return (
        "Stored text that counsel has not reviewed. Use it to brief a lawyer, not as a "
        "public legal position."
    )


def article_citation(article: LegalArticle, at: Optional[datetime.datetime] = None) -> dict:
    """One article, shaped for quoting rather than summarising."""
    at = at or utc_now()
    document = article.document
    return {
        "article_id": article.id,
        "law": document.title if document else None,
        "article_number": article.article_number,
        "heading": article.heading,
        # Verbatim. Paraphrasing a statute is how a wrong legal claim
        # gets made with confidence.
        "text": article.text,
        "language": article.language,
        "official_reference": article.official_reference,
        "in_force_from": article.in_force_from,
        "in_force_to": article.in_force_to,
        "current": article.in_force_to is None or article.in_force_to >= at,
        "counsel_reviewed": article.source_status in SIGNED_OFF,
        "text_version": article.text_version,
        "later_amendments": article.later_amendments or 0,
        # Consolidated, or original with nothing behind it.
        "reflects_amendments": not (article.later_amendments or 0),
        "status": article.source_status.value,
        "safe_use": _usage(article),
        "amended_note": article.amended_note,
    }


def allegation_label(attack_categories: dict) -> Optional[str]:
    """What to call the language that was searched for.

    Retrieval uses the vocabulary of every detected allegation at once,
    so naming one of them attributes the match to whichever key came
    first -- an article found on corruption terms was being reported as
    "the personal attack language". With more than one allegation in
    play the honest answer is that it was all of them.
    """
    if not attack_categories:
        return None
    if len(attack_categories) == 1:
        return next(iter(attack_categories))
    return None


def legal_reading(citations: list[dict], allegation: Optional[str]) -> dict:
    """The legal half of a response, stated as reading rather than ruling."""
    if not citations:
        return {
            "has_text": False,
            "headline": "No stored legal article matches this language.",
            "detail": (
                "The library holds nothing on point, so there is no text to quote. "
                "Say the party is taking advice rather than describing the law."
            ),
            "articles": [],
        }
    reviewed = [item for item in citations if item["counsel_reviewed"]]
    stale = [item for item in citations if not item.get("reflects_amendments", True)]
    subject = (
        f"the {allegation.replace('_', ' ')} language"
        if allegation else "the allegation language in this coverage"
    )
    return {
        "has_text": True,
        "headline": (
            f"{len(citations)} stored article(s) use {subject}"
            + (f", {len(reviewed)} counsel-reviewed." if reviewed else ", none counsel-reviewed.")
        ),
        "detail": (
            "These are the provisions whose own wording matches the allegation. That "
            "is a reading of the text, not a finding that the law covers what was "
            "reported; only a lawyer can say the second thing."
            + (
                f" {len(stale)} of them are text as first enacted with later amendments "
                "not applied."
                if stale else ""
            )
        ),
        "articles": citations,
    }
