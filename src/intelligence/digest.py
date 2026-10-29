"""A digest for a reader who does not work in media or politics.

The diaspora and general tiers were being handed the analyst's product with
the labels changed. The summary they saw read: "Found 12 relevant items
across 4 sources for this diaspora client. 3 high-priority risk signals
need review." That is a sentence written for an operator, and the product
vision is explicit that each client type should feel like its own product
rather than one dashboard with renamed tabs.

This answers the four questions that vision says a general reader actually
asks: what happened, who is in it, why they are seeing it, and where to
read the rest.

What it deliberately does not do is tell the reader how important a story
is. We do not know that. What we do know is how many outlets carried it and
whether anyone has confirmed it, so "why it matters" is expressed as those
two facts and nothing more. A story carried once is labelled as carried
once, in those words, because a reader outside the country has no other way
to tell a confirmed report from a single portal's claim.
"""

import datetime
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from src.models.database import (
    Article,
    Client,
    ClientType,
    ClientWatchlistItem,
    EntityType,
    StoryClusterArticle,
)
from src.processing.entities import corrected_entity_type, is_likely_entity_name
from src.search.predicates import is_client_publishable_entity

# Tiers that read the news rather than work on it. Journalists and analysts
# are deliberately not here: they want the source trail, not a simplification.
GENERAL_READER_TYPES = frozenset({ClientType.DIASPORA})

NAMES_PER_STORY = 4
STORIES_PER_DIGEST = 6


def is_general_reader(client: Client) -> bool:
    """Whether this client should get the plain digest instead of the analyst view."""
    return client.client_type in GENERAL_READER_TYPES


def story_reach(db: Session, articles: list[Article]) -> dict[int, dict]:
    """How widely each article's story was carried, from its cluster.

    One query for the whole digest. An article with no cluster yet is not
    treated as unreported -- it is treated as unknown, and the caller says
    so rather than claiming a single source.
    """
    article_ids = [article.id for article in articles]
    if not article_ids:
        return {}
    rows = (
        db.query(StoryClusterArticle)
        .filter(StoryClusterArticle.article_id.in_(article_ids))
        .all()
    )
    reach = {}
    for row in rows:
        cluster = row.cluster
        if cluster is None:
            continue
        reach[row.article_id] = {
            "source_count": cluster.source_count or 0,
            "status": cluster.status or "single_source",
        }
    return reach


def _people_in(article: Article, limit: int = NAMES_PER_STORY) -> list[str]:
    """Named people and organisations a client may be shown, in mention order."""
    names = []
    for mention in article.entity_mentions:
        entity = mention.entity
        if entity is None or not is_client_publishable_entity(entity):
            continue
        entity_type = corrected_entity_type(entity.name, entity.entity_type.value)
        if entity_type not in (EntityType.PERSON.value, EntityType.ORGANIZATION.value):
            continue
        if not is_likely_entity_name(entity.name, entity_type):
            continue
        if entity.name not in names:
            names.append(entity.name)
        if len(names) >= limit:
            break
    return names


def _followed_terms(watchlist: Iterable[ClientWatchlistItem]) -> list[str]:
    terms = []
    for item in watchlist:
        for value in (item.label, item.value):
            if value and value.strip() and value not in terms:
                terms.append(value.strip())
    return terms


def _why_you_see_this(article: Article, names: list[str], followed: list[str]) -> str:
    """Name the thing the reader follows that put this story in front of them."""
    haystack = f"{article.title or ''} {' '.join(names)}".casefold()
    matched = [term for term in followed if term.casefold() in haystack]
    if matched:
        return f"You follow {matched[0]}."
    return "This matched one of the topics you follow."


def _how_widely_reported(reach: Optional[dict]) -> tuple[str, str]:
    """Plain wording for how confirmed a story is, and a machine-readable tag.

    Said in full sentences a reader can act on, because "single_source" means
    nothing to someone reading from Melbourne.
    """
    if not reach:
        return (
            "We have not yet checked whether other outlets carried this.",
            "unknown",
        )
    count = reach.get("source_count", 0)
    if count >= 3:
        return (f"{count} outlets have reported this.", "widely_reported")
    if count == 2:
        return ("Two outlets have reported this.", "reported_twice")
    return (
        "Only one outlet has reported this so far, so treat it as unconfirmed.",
        "reported_once",
    )


def build_reader_digest(
    client: Client,
    articles: list[Article],
    watchlist: Iterable[ClientWatchlistItem],
    reach: dict[int, dict],
    days: int,
) -> dict:
    """What happened, who is in it, why you are seeing it, where to read it."""
    followed = _followed_terms(watchlist)
    window = "today" if days <= 1 else f"in the last {days} days"

    if not articles:
        return {
            "headline": f"Nothing new {window} about what you follow.",
            "summary": (
                "No story from the outlets we collect mentioned your topics "
                f"{window}. That does not always mean nothing happened."
            ),
            "stories": [],
            "note": _coverage_note(),
        }

    stories = []
    for article in articles[:STORIES_PER_DIGEST]:
        names = _people_in(article)
        published = article.published_at or article.fetched_at or article.ingested_at
        reported, confidence = _how_widely_reported(reach.get(article.id))
        stories.append({
            "article_id": article.id,
            "what_happened": article.title,
            "who_is_involved": names,
            "why_you_see_this": _why_you_see_this(article, names, followed),
            "how_widely_reported": reported,
            "confidence": confidence,
            "source_name": article.source.name if article.source else "Unknown",
            "url": article.url,
            "published_at": published.isoformat() if published else None,
        })

    outlets = len({article.source_id for article in articles})
    confirmed = sum(1 for story in stories if story["confidence"] == "widely_reported")
    single = sum(1 for story in stories if story["confidence"] == "reported_once")

    summary = [
        f"{len(stories)} {'story' if len(stories) == 1 else 'stories'} "
        f"{window} about what you follow, from {outlets} "
        f"{'outlet' if outlets == 1 else 'outlets'}."
    ]
    if confirmed:
        summary.append(f"{confirmed} of them were carried by several outlets.")
    if single:
        summary.append(
            f"{single} {'has' if single == 1 else 'have'} been reported by only one "
            "outlet so far."
        )

    return {
        "headline": _headline(stories, window),
        "summary": " ".join(summary),
        "stories": stories,
        "note": _coverage_note(),
    }


def _headline(stories: list[dict], window: str) -> str:
    """Lead with the name the reader follows, not with a count."""
    for story in stories:
        if story["who_is_involved"]:
            return f"{story['who_is_involved'][0]} is in the news {window}."
    count = len(stories)
    return f"{count} {'story' if count == 1 else 'stories'} {window} about what you follow."


def _coverage_note() -> str:
    return (
        "This covers the Macedonian outlets NewsIntel collects, not everything "
        "published. Open the original article for the full story."
    )
