"""Has this happened to this name before, and what does the archive know.

The product's own starter question is "Has this come up before?" and
until now the chat answered it with a lexical search over recent
articles -- which is a search for the words in the question, not a
search for an earlier occurrence of the thing. A client about to speak
needs three different answers told apart:

  yes, here it is, with dates and links;
  no, nothing like it is stored, and the archive is deep enough for
  that to mean something;
  we cannot see that far back.

Only the first two are facts about the world. The third is a fact about
us, and saying it is the difference between a product and a guess.
`entity_history.build_entity_history` already draws that line for the
dossier; this is the same line drawn for a specific allegation.

Over clusters, not articles
---------------------------
An episode is a story cluster, not an article. Four thousand articles
about one person over two years is not memory, it is a haystack; the
same coverage as a few hundred dated clusters is something a person can
read. Clusters also carry how far a story travelled, so an episode can
say "four outlets" rather than "four articles", which is the difference
between a story and one portal repeating itself.

What this is not
----------------
It is not a similarity search. docs/PRODUCT_DIRECTION.md section 3 asks
for embeddings over per-cluster records, which needs an embedding
provider and pgvector; neither exists here yet. This matches on the
accusation category and on the words of the subject, says which of the
two it used, and carries a link for every episode so that an operator
can check a claim in one click rather than trust a count.
"""

from __future__ import annotations

import dataclasses
import datetime
import re
from typing import Any, Iterable, Optional

import structlog
from sqlalchemy import func
from sqlalchemy.orm import Session

from src.clock import utc_now
from src.intelligence.entity_history import build_entity_history
from src.models.database import (
    Article,
    Entity,
    EntityMention,
    Source,
    StoryCluster,
    StoryClusterArticle,
)
from src.processing.attack_analysis import CATEGORY_TERMS, detect_attack_categories

logger = structlog.get_logger()

#: How far back an episode search looks. Longer than the response
#: pack's window, because the question is explicitly about history.
LOOKBACK_DAYS = 1095

#: Clusters examined before ranking. A cap, because a heavily covered
#: name can appear in thousands and the answer needs a handful.
CANDIDATE_LIMIT = 400

#: Episodes returned. More than this and it stops being an answer.
EPISODE_LIMIT = 6

#: How much older than the current coverage an episode has to be.
#: Without this the search returns the story being asked about, in the
#: form of whatever part of it the clusterer put in a second cluster:
#: a run against a real corpus reported a report from two days earlier
#: as a precedent, which is the same news cycle, not history.
MIN_GAP_DAYS = 7

#: Characters of a cluster's articles read for category detection.
#: Attack language sits in the lede where it sits at all.
SCAN_CHARS = 1500


@dataclasses.dataclass
class Episode:
    """One earlier story about this name, with what it was about."""

    cluster_id: int
    title: str
    first_published_at: Optional[datetime.datetime]
    last_published_at: Optional[datetime.datetime]
    source_count: int
    article_count: int
    status: str
    outlets: list[str]
    categories: list[str]
    article_ids: list[int]
    lead_url: Optional[str]
    mentions_of_entity: int

    def days_ago(self, now: datetime.datetime) -> Optional[int]:
        anchor = self.last_published_at or self.first_published_at
        return (now - anchor).days if anchor else None

    @property
    def spread_sentence(self) -> str:
        if self.source_count >= 3:
            return f"{self.source_count} outlets carried it."
        if self.source_count == 2:
            return "Two outlets carried it."
        return "One outlet carried it, so it was never corroborated."

    def as_dict(self, now: datetime.datetime) -> dict[str, Any]:
        return {
            "cluster_id": self.cluster_id,
            "title": self.title,
            "first_published_at": self.first_published_at.isoformat() if self.first_published_at else None,
            "last_published_at": self.last_published_at.isoformat() if self.last_published_at else None,
            "days_ago": self.days_ago(now),
            "source_count": self.source_count,
            "article_count": self.article_count,
            "status": self.status,
            "outlets": self.outlets,
            "categories": self.categories,
            "category_labels": [category.replace("_", " ") for category in self.categories],
            "spread": self.spread_sentence,
            "article_ids": self.article_ids,
            "lead_url": self.lead_url,
            "mentions_of_entity": self.mentions_of_entity,
        }


def _subject_terms(subject: str) -> list[str]:
    """The words of the question worth matching a title against."""
    words = re.findall(r"[\wА-Яа-яЃѓЌќЅѕЉљЊњЏџ]+", (subject or "").lower(), flags=re.UNICODE)
    return [word for word in dict.fromkeys(words) if len(word) >= 4][:10]


def candidate_episodes(
    db: Session,
    *,
    entity_id: int,
    before: datetime.datetime,
    since: datetime.datetime,
    limit: int = CANDIDATE_LIMIT,
) -> list[Episode]:
    """Every stored cluster about this name in the window, newest first.

    Bounded at both ends: ``before`` keeps the story being asked about
    out of its own precedent list, which would otherwise report every
    allegation as having happened before -- namely now.
    """
    rows = (
        db.query(
            StoryCluster,
            func.count(EntityMention.id).label("mentions"),
        )
        .join(StoryClusterArticle, StoryClusterArticle.cluster_id == StoryCluster.id)
        .join(EntityMention, EntityMention.article_id == StoryClusterArticle.article_id)
        .filter(
            EntityMention.entity_id == entity_id,
            StoryCluster.last_published_at.isnot(None),
            StoryCluster.last_published_at < before,
            StoryCluster.last_published_at >= since,
        )
        .group_by(StoryCluster.id)
        .order_by(StoryCluster.last_published_at.desc())
        .limit(max(1, limit))
        .all()
    )

    episodes: list[Episode] = []
    for cluster, mentions in rows:
        articles = (
            db.query(Article, Source)
            .join(StoryClusterArticle, StoryClusterArticle.article_id == Article.id)
            .outerjoin(Source, Source.id == Article.source_id)
            .filter(StoryClusterArticle.cluster_id == cluster.id)
            .all()
        )
        if not articles:
            continue
        outlets: list[str] = []
        categories: list[str] = []
        for article, source in articles:
            name = source.name if source else None
            if name and name not in outlets:
                outlets.append(name)
            text = f"{article.title or ''} {(article.content or '')[:SCAN_CHARS]}"
            for category in detect_attack_categories(text):
                if category not in categories:
                    categories.append(category)
        lead = max(
            (article for article, _ in articles),
            key=lambda item: item.published_at or datetime.datetime.min,
        )
        episodes.append(Episode(
            cluster_id=cluster.id,
            title=(cluster.title or lead.title or "").strip(),
            first_published_at=cluster.first_published_at,
            last_published_at=cluster.last_published_at,
            source_count=int(cluster.source_count or len(outlets)),
            article_count=int(cluster.article_count or len(articles)),
            status=cluster.status or "single_source",
            outlets=outlets,
            categories=categories,
            article_ids=[article.id for article, _ in articles],
            lead_url=lead.url,
            mentions_of_entity=int(mentions or 0),
        ))
    return episodes


def _matched(
    episode: Episode,
    categories: set[str],
    terms: list[str],
) -> Optional[str]:
    """Why this episode is a precedent, or None.

    Category first: "he was accused of corruption before" is the
    question being asked, and a shared category is the closest thing
    the archive has to that. Title words are the weaker fallback and
    are reported as such, never silently mixed in. With no allegation
    named at all, any earlier coverage -- labelled as the loose match
    it is.
    """
    if categories:
        if categories.intersection(episode.categories):
            return "same_accusation_category"
        if terms and any(term in episode.title.lower() for term in terms):
            return "subject_words_in_headline"
        return None
    if terms and any(term in episode.title.lower() for term in terms):
        return "subject_words_in_headline"
    # The question named no allegation -- "Has this come up before?" is
    # how the client screen phrases it -- so there is nothing to match
    # on and the honest reading is "any earlier coverage of this name".
    # Returning nothing because the question was vague reads as "no,
    # this has never happened", which is a different answer.
    return "any_earlier_coverage"


def search(
    db: Session,
    *,
    entity: Entity,
    subject: str = "",
    categories: Optional[Iterable[str]] = None,
    before: Optional[datetime.datetime] = None,
    lookback_days: int = LOOKBACK_DAYS,
    limit: int = EPISODE_LIMIT,
    min_gap_days: int = MIN_GAP_DAYS,
    now: Optional[datetime.datetime] = None,
) -> dict[str, Any]:
    """Earlier episodes about this name, and what the archive can show.

    ``before`` is the start of the coverage being asked about, so that
    the current story is not returned as its own precedent.
    """
    now = now or utc_now()
    before = before or now
    cutoff = before - datetime.timedelta(days=max(0, min_gap_days))
    since = before - datetime.timedelta(days=lookback_days)

    wanted = {
        category for category in (categories or [])
        if category in CATEGORY_TERMS
    }
    terms = _subject_terms(subject)

    mention_dates = [
        row[0] for row in (
            db.query(Article.published_at)
            .join(EntityMention, EntityMention.article_id == Article.id)
            .filter(EntityMention.entity_id == entity.id)
            .all()
        )
        if row[0]
    ]
    corpus_start = (
        db.query(Article.published_at)
        .order_by(Article.published_at.asc())
        .limit(1)
        .scalar()
    )
    history = build_entity_history(mention_dates, now, corpus_start)

    episodes = candidate_episodes(
        db, entity_id=entity.id, before=cutoff, since=since,
    )
    matched: list[tuple[Episode, str]] = []
    for episode in episodes:
        reason = _matched(episode, wanted, terms)
        if reason:
            matched.append((episode, reason))

    # Widest spread first, then most recent: a story four outlets
    # carried is a precedent, one portal repeating itself is not.
    matched.sort(
        key=lambda pair: (
            pair[0].source_count,
            pair[0].last_published_at or datetime.datetime.min,
        ),
        reverse=True,
    )
    chosen = matched[:max(1, limit)]

    reasons = {reason for _, reason in chosen}
    signal = (
        "same_accusation_category" if "same_accusation_category" in reasons
        else "subject_words_in_headline" if "subject_words_in_headline" in reasons
        else "any_earlier_coverage" if reasons
        else None
    )

    return {
        "entity_id": entity.id,
        "entity_name": entity.name,
        "subject": subject,
        "categories_searched": sorted(wanted),
        "terms_searched": terms,
        "lookback_days": lookback_days,
        "min_gap_days": min_gap_days,
        "window_start": since.date().isoformat(),
        "before": before.date().isoformat(),
        "older_than": cutoff.date().isoformat(),
        "clusters_examined": len(episodes),
        "signal": signal,
        "basis": BASIS,
        "episodes": [episode.as_dict(now) for episode, _ in chosen],
        "match_reasons": sorted({reason for _, reason in chosen}),
        "archive": {
            "depth": history["depth"],
            "first_seen": history["first_seen"].date().isoformat() if history["first_seen"] else None,
            "months_held": history["months_held"],
            "mentions_held": history["mentions_held"],
            "sparse_years": history["sparse_years"],
            "can_support_first_time_claim": history["can_support_first_time_claim"],
            "reason": history["first_time_reason"],
            "note": history["note"],
        },
        **_verdict(chosen, history, entity),
    }


BASIS = (
    "Earlier story clusters mentioning this name that carry the same "
    "accusation category, or the subject's words in the headline; where the "
    "question names no allegation, any earlier coverage of the name. Matched "
    "on language, not meaning, so open the linked episodes before relying on "
    "a count."
)

#: Said in the answer when the match was the loosest of the three, so a
#: reader is not shown unrelated episodes under a sentence that reads
#: like a finding.
LOOSE_MATCH_NOTE = (
    "The question named no specific allegation, so these are the earlier "
    "stories about this name, not earlier instances of the same thing."
)


def _verdict(
    chosen: list[tuple[Episode, str]],
    history: dict[str, Any],
    entity: Entity,
) -> dict[str, str]:
    """The three answers, told apart.

    The one that matters is the third. "No earlier case" and "we cannot
    see far enough back to say" look identical in a count and are
    opposite in meaning, and a client who repeats the first when the
    second is true has said something untrue in public.
    """
    # How much history there is behind a hit, said beside the hit. One
    # episode inside a two-day archive is not a pattern, and a headline
    # that only counts episodes reads as though it were.
    shallow = history["depth"] in {"none", "shallow"}
    caveat = (
        " The archive holds "
        f"{history['mentions_held']} mention(s) of this name over "
        f"{history['months_held']} month(s), so this is an earlier occurrence, "
        "not evidence of a pattern."
        if shallow else ""
    )
    loose = bool(chosen) and all(reason == "any_earlier_coverage" for _, reason in chosen)
    if chosen:
        episode, _ = chosen[0]
        return {
            "status": "precedent_found",
            "archive_is_shallow": shallow,
            "match_is_loose": loose,
            "headline": (
                f"{len(chosen)} earlier episode(s) stored about {entity.name}, "
                f"the widest carried by {episode.source_count} outlet(s)."
                + caveat
            ),
            "guidance": (
                (LOOSE_MATCH_NOTE + " " if loose else "")
                + "Read the linked episodes before using them. What was said "
                "last time is what a repeat has to stay consistent with: a "
                "changed line becomes the story."
            ),
        }
    if history["can_support_first_time_claim"]:
        return {
            "status": "no_precedent",
            "archive_is_shallow": shallow,
            "match_is_loose": False,
            "headline": (
                f"Nothing matching is stored about {entity.name} in the archive, "
                "which holds enough history for that to mean something."
            ),
            "guidance": (
                "This still describes what was collected, not what happened. "
                "It supports 'we have no record of this before', not 'this has "
                "never happened'."
            ),
        }
    return {
        "status": "archive_too_shallow",
        "archive_is_shallow": shallow,
        "match_is_loose": False,
        "headline": (
            f"The archive does not go back far enough to say whether this has "
            f"happened to {entity.name} before."
        ),
        "guidance": (
            "Do not say this is the first time. " + str(history["first_time_reason"])
        ),
    }
