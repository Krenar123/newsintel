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

from src import phrasebook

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
from src.search.watchlist_matching import matched_term, watchlist_terms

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
            # Which story this is, so the digest can show it once.
            "cluster_id": row.cluster_id,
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
    """Every name the reader follows, label first so it reads best."""
    values = [value for item in watchlist for value in (item.label, item.value)]
    return watchlist_terms(*values)


def _why_you_see_this(
    article: Article, names: list[str], followed: list[str],
    language: Optional[str] = None,
) -> str:
    """Name the thing the reader follows that put this story in front of them.

    A value listing several names for one subject was tested as a single
    literal string, which is in no article, so this line fell through to
    the generic wording for every story -- the one sentence in the digest
    whose whole job is to be specific.
    """
    haystack = f"{article.title or ''} {' '.join(names)}"
    matched = matched_term(haystack, followed)
    if matched:
        return phrasebook.phrase("digest.why.followed", language, term=matched)
    return phrasebook.phrase("digest.why.generic", language)


def _how_widely_reported(
    reach: Optional[dict], language: Optional[str] = None,
) -> tuple[str, str]:
    """Plain wording for how confirmed a story is, and a machine-readable tag.

    Said in full sentences a reader can act on, because "single_source" means
    nothing to someone reading from Melbourne.
    """
    if not reach:
        return (phrasebook.phrase("digest.reach.unknown", language), "unknown")
    count = reach.get("source_count", 0)
    if count >= 3:
        return (
            phrasebook.phrase("digest.reach.many", language, count=count),
            "widely_reported",
        )
    if count == 2:
        return (phrasebook.phrase("digest.reach.two", language), "reported_twice")
    return (phrasebook.phrase("digest.reach.one", language), "reported_once")


def build_reader_digest(
    client: Client,
    articles: list[Article],
    watchlist: Iterable[ClientWatchlistItem],
    reach: dict[int, dict],
    days: int,
) -> dict:
    """What happened, who is in it, why you are seeing it, where to read it."""
    followed = _followed_terms(watchlist)
    language = getattr(client, "language", None)
    window = (
        phrasebook.phrase("digest.window.today", language) if days <= 1
        else phrasebook.phrase("digest.window.days", language, days=days)
    )

    if not articles:
        return {
            "headline": phrasebook.phrase(
                "digest.nothing.headline", language, window=window,
            ),
            "summary": phrasebook.phrase(
                "digest.nothing.summary", language, window=window,
            ),
            "stories": [],
            "note": _coverage_note(language),
        }

    # One entry per story, not per article. Four outlets carrying the
    # same bus-fare rise filled four of the six slots in a digest whose
    # whole promise is that the reader does not have to read every
    # portal -- and each copy announced "4 outlets have reported this",
    # which was the product knowing and still printing it four times.
    grouped: dict = {}
    for article in articles:
        article_reach = reach.get(article.id)
        key = (
            ("cluster", article_reach["cluster_id"])
            if article_reach and article_reach.get("cluster_id") is not None
            else ("article", article.id)
        )
        group = grouped.get(key)
        if group is None:
            if len(grouped) >= STORIES_PER_DIGEST:
                continue
            grouped[key] = {"lead": article, "reach": article_reach, "outlets": []}
            group = grouped[key]
        name = article.source.name if article.source else "Unknown"
        if name not in group["outlets"]:
            group["outlets"].append(name)

    stories = []
    for group in grouped.values():
        article = group["lead"]
        names = _people_in(article)
        published = article.published_at or article.fetched_at or article.ingested_at
        reported, confidence = _how_widely_reported(group["reach"], language)
        lead_outlet = article.source.name if article.source else "Unknown"
        stories.append({
            "article_id": article.id,
            "what_happened": article.title,
            "who_is_involved": names,
            "why_you_see_this": _why_you_see_this(
                article, names, followed, language,
            ),
            "how_widely_reported": reported,
            "confidence": confidence,
            "source_name": lead_outlet,
            # The other outlets this reader's own matches came from.
            # Fewer than the cluster's total, and the ones they can open.
            "also_reported_by": [
                name for name in group["outlets"] if name != lead_outlet
            ],
            "url": article.url,
            "published_at": published.isoformat() if published else None,
        })

    # Counted over the stories shown. Counting outlets over every
    # matched article while counting stories after the cap produced
    # "6 stories, from 6 outlets" out of three stories and four papers.
    outlets = len({story["source_name"] for story in stories}
                  | {name for story in stories for name in story["also_reported_by"]})
    confirmed = sum(1 for story in stories if story["confidence"] == "widely_reported")
    single = sum(1 for story in stories if story["confidence"] == "reported_once")

    summary = [phrasebook.counted(
        "digest.count", len(stories), language,
        window=window,
        outlets=phrasebook.counted("digest.outlets", outlets, language),
    )]
    if confirmed:
        summary.append(phrasebook.counted("digest.confirmed", confirmed, language))
    if single:
        summary.append(phrasebook.counted("digest.single", single, language))

    return {
        "headline": _headline(stories, window, language),
        "summary": " ".join(summary),
        "stories": stories,
        "note": _coverage_note(language),
    }


def _headline(
    stories: list[dict], window: str, language: Optional[str] = None,
) -> str:
    """Lead with the name the reader follows, not with a count."""
    for story in stories:
        if story["who_is_involved"]:
            return phrasebook.phrase(
                "digest.headline.named", language,
                name=story["who_is_involved"][0], window=window,
            )
    return phrasebook.counted(
        "digest.headline.counted", len(stories), language, window=window,
    )


def _coverage_note(language: Optional[str] = None) -> str:
    return phrasebook.phrase("digest.note", language)
