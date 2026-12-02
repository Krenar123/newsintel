"""The week in Macedonian politics, with sources, for anybody.

Why this is free and public
---------------------------
It is the cheapest acquisition channel the product has. A weekly "what
happened, with sources" that a reader abroad forwards to someone is how
the next client hears of this. That is the owner's decision, recorded
in docs/PRODUCT_DIRECTION.md section 5, and it shapes two things here:

**It is generated once and served many times.** A scheduled job on
Sunday evening composes the brief and stores it; the endpoint reads the
stored row. A public endpoint that generated on request would be an
unauthenticated path to a paid model call, which is a bill anyone on
the internet could run up.

**It only ever names an approved entity.** The review gate exists
because the local extractors are wrong about Macedonian names often
enough to matter (evals/entity_extraction/README.md: 52% precision).
A wrong name in a client's private review queue is a task; a wrong name
in a public newsletter is a correction, and possibly a lawyer.

What it will not say
--------------------
How important a story is. We do not know that. What we know is how many
outlets carried it and whether any of them are reliable, so the weight
of a story is expressed as those two facts in plain words -- "four
outlets reported this", "only one outlet has reported this so far" --
and never as an adjective.
"""

from __future__ import annotations

import dataclasses
import datetime
from typing import Any, Optional

import structlog
from sqlalchemy import func
from sqlalchemy.orm import Session

from config import settings
from src.clock import utc_now
from src.models.database import (
    Article,
    Entity,
    EntityMention,
    SavedBriefing,
    Source,
    StoryCluster,
    StoryClusterArticle,
)
from src.search.normalization import search_variants
from src.search.client_articles import active_article_filter
from src.search.predicates import client_publishable_entity_filter

logger = structlog.get_logger()

#: What a stored weekly brief is called in `saved_briefings.briefing_type`.
#: The public one carries `client_id = NULL`, which is also what keeps it
#: out of every client's own list -- those queries all filter on the id.
BRIEFING_TYPE = "weekly_brief"

#: Enough to be worth reading, few enough to be read. Past this the
#: newsletter becomes the article list it is meant to save you from.
STORIES_PER_BRIEF = 8
NAMES_PER_BRIEF = 6
#: Characters of an article kept as evidence for the model. News is
#: written lede-first and eight of these go in one prompt.
EVIDENCE_CHARS = 1200


@dataclasses.dataclass(frozen=True)
class WeekWindow:
    """The finished week a brief covers: Monday 00:00 to Sunday 24:00 UTC."""

    start: datetime.datetime
    end: datetime.datetime

    @property
    def label(self) -> str:
        last_day = self.end - datetime.timedelta(seconds=1)
        if self.start.month == last_day.month:
            return f"{self.start.day}–{last_day.day} {last_day:%B %Y}"
        return f"{self.start:%-d %B} – {last_day:%-d %B %Y}"

    def as_dict(self) -> dict[str, str]:
        return {"start": self.start.isoformat(), "end": self.end.isoformat()}


def week_window(now: Optional[datetime.datetime] = None) -> WeekWindow:
    """The most recent complete week.

    A brief sent on Sunday evening covers the week that is ending, not
    the one before it, so the boundary is the Monday of the current
    week: run it at 19:00 Sunday and you get Monday through that
    Sunday evening.
    """
    moment = now or utc_now()
    midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    start = midnight - datetime.timedelta(days=midnight.weekday())
    return WeekWindow(start=start, end=start + datetime.timedelta(days=7))


@dataclasses.dataclass
class BriefStory:
    """One story, and how far it travelled."""

    cluster_id: int
    title: str
    source_count: int
    article_count: int
    status: str
    outlets: list[str]
    lead_url: Optional[str]
    lead_source: Optional[str]
    lead_published_at: Optional[datetime.datetime]
    article_ids: list[int]
    extract: str

    @property
    def spread_sentence(self) -> str:
        """How widely it was carried, in words a reader can act on.

        "single_source" means nothing to somebody reading from
        Melbourne, and this is the sentence that stops a single
        portal's claim being read as a confirmed fact.
        """
        if self.source_count >= 3:
            return f"{self.source_count} outlets reported this."
        if self.source_count == 2:
            return "Two outlets reported this."
        return "Only one outlet has reported this so far, so treat it as unconfirmed."

    def as_dict(self) -> dict[str, Any]:
        return {
            "cluster_id": self.cluster_id,
            "title": self.title,
            "source_count": self.source_count,
            "article_count": self.article_count,
            "status": self.status,
            "outlets": self.outlets,
            "spread": self.spread_sentence,
            "lead_url": self.lead_url,
            "lead_source": self.lead_source,
            "published_at": self.lead_published_at.isoformat() if self.lead_published_at else None,
            "article_ids": self.article_ids,
        }


@dataclasses.dataclass
class WeeklyBrief:
    """A composed brief, before or after it is stored."""

    country_code: str
    window: WeekWindow
    headline: str
    opening: str
    stories: list[BriefStory]
    names: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    #: Written prose when a model produced it and the citations checked
    #: out; the extractive version otherwise. `generation.mode` says which.
    body: list[str]
    generation: dict[str, Any]
    article_count: int

    def as_payload(self) -> dict[str, Any]:
        return {
            "headline": self.headline,
            "opening": self.opening,
            "window": self.window.as_dict(),
            "window_label": self.window.label,
            "stories": [story.as_dict() for story in self.stories],
            "names": self.names,
            "citations": self.citations,
            "body": self.body,
            "generation": self.generation,
            "article_count": self.article_count,
            "disclaimer": DISCLAIMER,
        }


DISCLAIMER = (
    "Every line here comes from a stored article and names the outlet that "
    "published it. A story carried by one outlet is marked as such and has "
    "not been confirmed by anybody else."
)


def _clean_title(title: str, outlets: list[str]) -> str:
    """Drop the outlet a scraper appended to a headline.

    Most Macedonian portals end the page title with their own name --
    "... - Нова Македонија", "... | Press24". The brief names the outlet
    on the next line, so leaving it in the headline reads as a stutter
    and, in a public newsletter, as sloppiness.
    """
    cleaned = (title or "").strip()
    # Through search_variants, because the source is registered under a
    # Latin name ("Nova Makedonija") and writes its own in Cyrillic
    # ("Нова Македонија"). Comparing the two directly strips nothing.
    names = {
        variant
        for outlet in outlets
        for variant in search_variants(outlet)
        if variant
    }
    for name in sorted(names, key=len, reverse=True):
        for separator in (" - ", " | ", " – ", " — ", " · "):
            suffix = f"{separator}{name}"
            if cleaned.casefold().endswith(suffix):
                return cleaned[: -len(suffix)].strip()
    return cleaned


def select_stories(
    db: Session,
    *,
    country_code: str,
    window: WeekWindow,
    limit: int = STORIES_PER_BRIEF,
) -> list[BriefStory]:
    """The week's stories, widest spread first.

    Ranked by how many outlets carried a story rather than by how many
    articles it produced: ten pieces from one portal is a campaign, four
    pieces from four portals is a week's news.
    """
    clusters = (
        db.query(StoryCluster)
        .filter(
            StoryCluster.country_code == country_code,
            StoryCluster.last_published_at >= window.start,
            StoryCluster.last_published_at < window.end,
        )
        .order_by(
            StoryCluster.source_count.desc(),
            StoryCluster.article_count.desc(),
            StoryCluster.average_reliability.desc(),
            StoryCluster.last_published_at.desc(),
        )
        .limit(max(1, limit))
        .all()
    )

    stories: list[BriefStory] = []
    for cluster in clusters:
        rows = (
            db.query(Article, Source)
            .join(StoryClusterArticle, StoryClusterArticle.article_id == Article.id)
            .outerjoin(Source, Source.id == Article.source_id)
            .filter(StoryClusterArticle.cluster_id == cluster.id)
            .order_by(Article.published_at.desc().nullslast())
            .all()
        )
        if not rows:
            continue
        lead_article, lead_source = rows[0]
        outlets = []
        for _, source in rows:
            name = source.name if source else None
            if name and name not in outlets:
                outlets.append(name)
        stories.append(BriefStory(
            cluster_id=cluster.id,
            title=_clean_title(cluster.title or lead_article.title or "", outlets),
            source_count=int(cluster.source_count or len(outlets)),
            article_count=int(cluster.article_count or len(rows)),
            status=cluster.status or "single_source",
            outlets=outlets,
            lead_url=lead_article.url,
            lead_source=lead_source.name if lead_source else None,
            lead_published_at=lead_article.published_at,
            article_ids=[article.id for article, _ in rows],
            extract=(lead_article.content or "")[:EVIDENCE_CHARS].strip(),
        ))
    return stories


def top_names(
    db: Session,
    *,
    stories: list[BriefStory],
    limit: int = NAMES_PER_BRIEF,
    min_stories: int = 2,
) -> list[dict[str, Any]]:
    """Names that run through more than one of the week's stories.

    Ranked by how many of the brief's stories a name appears in, not by
    how often it is mentioned, and omitted entirely when no name spans
    two. Both rules exist because the obvious versions produce lists
    that say nothing:

    Counted over the whole week, the top names in a test corpus were an
    MMA fighter and a Formula One driver, 46 mentions each, because one
    portal's sports widget is scraped into every article it publishes.
    Counted over the brief's own articles, every name tied on one
    mention and the ordering was arbitrary -- a list of six names in no
    order, which is furniture.

    `client_publishable_entity_filter` is the same gate a paying client
    sees, applied here for a stricter reason: a model-proposed name that
    turns out to be wrong is a task in a review queue when it is
    private, and a correction notice when it is in a public newsletter.
    """
    story_of: dict[int, int] = {}
    for index, story in enumerate(stories):
        for article_id in story.article_ids:
            story_of.setdefault(article_id, index)
    if not story_of:
        return []

    rows = (
        db.query(Entity.id, Entity.name, Entity.entity_type, EntityMention.article_id)
        .join(EntityMention, EntityMention.entity_id == Entity.id)
        .filter(
            client_publishable_entity_filter(),
            EntityMention.article_id.in_(list(story_of)),
        )
        .all()
    )

    seen: dict[int, dict[str, Any]] = {}
    for entity_id, name, entity_type, article_id in rows:
        record = seen.setdefault(entity_id, {
            "entity_id": entity_id,
            "name": name,
            "entity_type": getattr(entity_type, "value", str(entity_type)),
            "stories": set(),
            "mention_count": 0,
        })
        record["mention_count"] += 1
        record["stories"].add(story_of[article_id])

    ranked = sorted(
        (record for record in seen.values() if len(record["stories"]) >= min_stories),
        key=lambda record: (len(record["stories"]), record["mention_count"]),
        reverse=True,
    )
    return [
        {
            "entity_id": record["entity_id"],
            "name": record["name"],
            "entity_type": record["entity_type"],
            "story_count": len(record["stories"]),
            "mention_count": record["mention_count"],
        }
        for record in ranked[:max(1, limit)]
    ]


def evidence_for(stories: list[BriefStory]) -> list[dict[str, Any]]:
    """The labelled evidence a model is allowed to write from."""
    evidence = []
    for index, story in enumerate(stories, start=1):
        evidence.append({
            "label": f"S{index}",
            "title": story.title,
            "outlet": story.lead_source or "unknown outlet",
            "outlets_that_carried_it": story.outlets,
            "how_widely_reported": story.spread_sentence,
            "published_at": story.lead_published_at.isoformat() if story.lead_published_at else None,
            "content": story.extract,
        })
    return evidence


def citations_for(stories: list[BriefStory]) -> list[dict[str, Any]]:
    return [
        {
            "label": f"S{index}",
            "title": story.title,
            "source_name": story.lead_source,
            "url": story.lead_url,
            "published_at": story.lead_published_at.isoformat() if story.lead_published_at else None,
            "source_count": story.source_count,
            "spread": story.spread_sentence,
        }
        for index, story in enumerate(stories, start=1)
    ]


TASK = (
    "Write a short weekly brief on what happened in North Macedonian "
    "politics and public life this week, for a general reader who may be "
    "abroad and does not follow it daily."
)

INSTRUCTIONS = """\
- One short paragraph per story, in the order given, at most six sentences each.
- Name the outlet that reported it and end every factual sentence with its label.
- Where the evidence says only one outlet carried a story, say so in that \
paragraph. Never describe a single-outlet report as established.
- No adjectives about importance, no speculation about motive, and no \
prediction. Say what was reported and by whom.
- Plain English. No jargon, no party-political framing of your own.
"""


def _extractive_body(stories: list[BriefStory]) -> list[str]:
    """The brief with no model involved.

    This is not a placeholder: no `AI_API_KEY` has ever been configured
    on this product, so until one is, this is the brief that ships. It
    says less than written prose and everything it says is checkable.
    """
    paragraphs = []
    for index, story in enumerate(stories, start=1):
        outlets = story.outlets[:4]
        carried = ", ".join(outlets) if outlets else (story.lead_source or "an outlet")
        more = f" and {story.source_count - len(outlets)} more" if story.source_count > len(outlets) else ""
        paragraphs.append(
            f"{story.title} [S{index}] {story.spread_sentence} "
            f"Carried by {carried}{more}."
        )
    return paragraphs


def _opening(stories: list[BriefStory], article_count: int, window: WeekWindow) -> str:
    multi = sum(1 for story in stories if story.source_count >= 2)
    if not stories:
        # Two different silences, and only one of them is a collection
        # gap. With articles on file and no clusters over them, saying
        # "no stored coverage" blames the scrapers for the clustering
        # job not having run -- and sends somebody to fix the wrong
        # thing.
        if article_count:
            # "article(s)" is a developer's plural, and this sentence
            # is the first thing a reader of the free brief sees on a
            # week the clustering has not run. The branch below
            # already spells "story"/"stories" out; this one did not.
            # "article(s)" is a developer's plural, and this sentence
            # is the first thing a reader of the free brief sees on a
            # week the clustering has not run. The verb has to agree
            # with it, or fixing the noun alone just moves the error.
            counted = (
                "1 article was" if article_count == 1
                else f"{article_count} articles were"
            )
            return (
                f"{counted} collected in {window.label}, and none of them "
                "has been grouped into a story yet. Nothing below is "
                "missing from the week; the grouping has not run."
            )
        return (
            f"No stored coverage for {window.label}. This is a gap in what we "
            "collected, not a quiet week."
        )
    return (
        f"{article_count} articles were collected in {window.label}. "
        f"{len(stories)} {'story' if len(stories) == 1 else 'stories'} below, "
        f"{multi} of them carried by more than one outlet."
    )


def _collected_count(db: Session, *, country_code: str, window: WeekWindow) -> int:
    """How many articles this brief was drawn from.

    The first sentence a reader sees is this number, and it used to
    count every article in the database for the week -- every country,
    and the ones the quality audit had already excluded. The stories
    below it are selected from one country's clusters, so on a database
    holding a second country the brief said "1,701 articles were
    collected" over eight Macedonian stories, 500 of those articles
    being Serbian and none of them having informed a line of it.

    `scripts/add_country.py` exists, so the second country is a matter
    of when. Counting what the brief is actually about costs a join.
    """
    return (
        db.query(func.count(Article.id))
        .join(Source, Source.id == Article.source_id)
        .filter(
            Source.country_code == country_code,
            Article.published_at >= window.start,
            Article.published_at < window.end,
            active_article_filter(),
        )
        .scalar()
    ) or 0


def compose(
    db: Session,
    *,
    country_code: str = "mk",
    window: Optional[WeekWindow] = None,
    ai: Optional[Any] = None,
    limit: int = STORIES_PER_BRIEF,
    now: Optional[datetime.datetime] = None,
) -> WeeklyBrief:
    """Build the week's brief, with a model if one is configured."""
    window = window or week_window(now)
    stories = select_stories(db, country_code=country_code, window=window, limit=limit)
    names = top_names(db, stories=stories)
    article_count = _collected_count(db, country_code=country_code, window=window)

    body = _extractive_body(stories)
    generation: dict[str, Any] = {
        "mode": "local",
        "provider": None,
        "model": None,
        "grounding_validated": False,
        "reason": "No model was asked.",
    }

    if stories:
        if ai is None:
            from src.intelligence.grounded_ai import GroundedAI

            ai = GroundedAI()
        if getattr(ai, "available", False):
            result = ai.generate_json(
                task=TASK,
                instructions=INSTRUCTIONS,
                evidence=evidence_for(stories),
                max_tokens=settings.weekly_brief_max_output_tokens,
                model=settings.weekly_brief_model,
                effort=settings.weekly_brief_effort,
            )
            generation = result.metadata()
            if result.accepted:
                written = result.payload.get("answer") or result.payload.get("summary") or ""
                paragraphs = [line.strip() for line in str(written).split("\n") if line.strip()]
                if paragraphs:
                    body = paragraphs
                else:
                    # Accepted and empty is not an answer. Keep the
                    # extractive brief rather than publish a blank page.
                    generation["reason"] = "Model returned no paragraphs; kept the local brief."
                    generation["mode"] = "local"

    last_day = window.end - datetime.timedelta(seconds=1)
    return WeeklyBrief(
        country_code=country_code,
        window=window,
        headline=f"North Macedonia: the week of {window.label}",
        opening=_opening(stories, int(article_count), window),
        stories=stories,
        names=names,
        citations=citations_for(stories),
        body=body,
        generation=generation,
        article_count=int(article_count),
    )


def store(db: Session, brief: WeeklyBrief) -> SavedBriefing:
    """Save the brief, replacing any earlier one for the same week.

    Re-running the job must not leave a reader two briefs for one week
    with no way to tell which is current.
    """
    existing = (
        db.query(SavedBriefing)
        .filter(
            SavedBriefing.client_id.is_(None),
            SavedBriefing.briefing_type == BRIEFING_TYPE,
            SavedBriefing.country_code == brief.country_code,
            SavedBriefing.topic == brief.window.start.date().isoformat(),
        )
        .first()
    )
    payload = brief.as_payload()
    article_ids = sorted({
        article_id for story in brief.stories for article_id in story.article_ids
    })
    if existing:
        existing.title = brief.headline
        existing.payload = payload
        existing.source_article_ids = article_ids
        existing.confidence = {"generation": brief.generation}
        return existing

    row = SavedBriefing(
        client_id=None,
        briefing_type=BRIEFING_TYPE,
        title=brief.headline,
        country_code=brief.country_code,
        # The week this covers, so re-running replaces rather than piles up.
        topic=brief.window.start.date().isoformat(),
        folder="weekly",
        payload=payload,
        source_article_ids=article_ids,
        confidence={"generation": brief.generation},
    )
    db.add(row)
    db.flush()
    return row


def latest(db: Session, *, country_code: str = "mk") -> Optional[SavedBriefing]:
    """The most recent stored public brief, or nothing."""
    return (
        db.query(SavedBriefing)
        .filter(
            SavedBriefing.client_id.is_(None),
            SavedBriefing.briefing_type == BRIEFING_TYPE,
            SavedBriefing.country_code == country_code,
        )
        .order_by(SavedBriefing.topic.desc())
        .first()
    )
