"""Which stored articles a client may be shown, and which match their watchlist.

Two separate questions, both answered here because they are always asked
together. Fitness comes first: a scraped page that failed its quality
checks, or one an operator excluded, never reaches a client-facing pack
however well it matches. Matching comes second, by entity mention, by
source, or by text, depending on how the watchlist item was set up.

Every client-facing surface -- the dashboard, the daily brief, the
response pack, the attack timeline, the precedent search -- selects its
articles through here, so the quality bar is one decision rather than one
per endpoint.
"""

import datetime
from typing import Optional
from urllib.parse import urlparse

from sqlalchemy import and_, func, or_, select, union_all
from sqlalchemy.orm import Session

from src.ingestion.scraper import ArticleScraper
from src.models.database import (
    Article,
    Client,
    ClientWatchlistItem,
    EntityMention,
    Source,
    WatchlistItemType,
)
from src.search.predicates import article_text_match


def active_article_filter():
    return or_(Article.quality_status == None, Article.quality_status != "excluded")


def stored_article_quality_reasons(article: Article) -> list[str]:
    reasons = []
    url = article.url or ""
    title = article.title or ""
    content = article.content or ""
    source_domain = ""
    if article.source and article.source.url:
        source_domain = urlparse(article.source.url).netloc.replace("www.", "")

    reject_reason = ArticleScraper._url_reject_reason(url, source_domain=source_domain)
    if reject_reason not in {None, "external_domain", "not_in_include_patterns"}:
        reasons.append(reject_reason)
    is_rss = (article.ingestion_method or "").lower() == "rss"
    min_word_count = 15 if is_rss else 40
    min_unique_words = 8 if is_rss else 25
    if len(content.split()) < min_word_count:
        reasons.append("short_content")
    if ArticleScraper._content_quality_error(
        title=title,
        content=content,
        canonical_url=url,
        published_at=article.published_at,
        min_word_count=min_word_count,
        min_unique_words=min_unique_words,
    ):
        reasons.append("content_quality")
    return sorted(set(reasons))


def matching_watchlist_articles(
    db: Session,
    client: Client,
    watchlist: list[ClientWatchlistItem],
    since: datetime.datetime,
    limit: int = 20,
) -> list[Article]:
    """Find recent articles/posts matching a client's tracked items."""
    if not watchlist:
        return []

    date_column = func.coalesce(
        Article.published_at, Article.fetched_at, Article.ingested_at
    )
    recent_condition = (
        date_column >= since
        if db.get_bind().dialect.name == "postgresql"
        else _recent_article_filter(since)
    )
    query = (
        db.query(Article)
        .join(Source, Source.id == Article.source_id)
        .filter(Source.country_code == client.country_code)
        .filter(active_article_filter())
        .filter(recent_condition)
    )

    conditions = []
    entity_ids = [
        item.entity_id for item in watchlist
        if item.entity_id and item.item_type in (
            WatchlistItemType.ENTITY,
            WatchlistItemType.OPPONENT,
        )
    ]
    source_ids = [
        item.source_id for item in watchlist
        if item.source_id and item.item_type == WatchlistItemType.SOURCE
    ]
    keywords = [
        item.value.strip() for item in watchlist
        if item.value and item.item_type in (
            WatchlistItemType.KEYWORD,
            WatchlistItemType.TOPIC,
            WatchlistItemType.FACEBOOK_PAGE,
        )
    ]

    if entity_ids:
        mentioned_articles = select(EntityMention.article_id).where(
            EntityMention.entity_id.in_(entity_ids)
        )
        conditions.append(Article.id.in_(mentioned_articles))
    if source_ids:
        conditions.append(Article.source_id.in_(source_ids))
    for keyword in keywords:
        condition = article_text_match(db, [keyword])
        if condition is not None:
            conditions.append(condition)

    if not conditions:
        return []

    if len(conditions) == 1:
        query = query.filter(conditions[0])
    else:
        # PostgreSQL can choose a very poor plan for OR across entity, source,
        # and full-text predicates. Resolve each indexed predicate separately.
        id_queries = [
            select(Article.id)
            .join(Source, Source.id == Article.source_id)
            .filter(Source.country_code == client.country_code)
            .filter(active_article_filter())
            .filter(recent_condition)
            .filter(condition)
            for condition in conditions
        ]
        matched_ids = union_all(*id_queries).subquery()
        query = query.filter(Article.id.in_(select(matched_ids.c.id)))

    articles = (
        query
        .order_by(date_column.desc())
        .limit(limit * 2)
        .all()
    )
    return [article for article in articles if is_client_usable_article(article)][:limit]


def articles_for_watchlist_item(
    db: Session,
    item: ClientWatchlistItem,
    since: datetime.datetime,
    limit: int = 100,
) -> list[tuple[Article, Optional[float], int]]:
    """Matched articles, newest first.

    ``limit`` bounds the SQL read and half of it bounds what survives the
    client-usability filter, which is the shape the dashboard has always had.
    A precedent search asks for a deeper sample over a much longer window.
    """
    kept = max(limit // 2, 1)
    date_column = func.coalesce(
        Article.published_at, Article.fetched_at, Article.ingested_at
    )

    if item.entity_id:
        rows = (
            db.query(Article, EntityMention.sentiment_score, EntityMention.mention_count)
            .join(EntityMention, EntityMention.article_id == Article.id)
            .filter(EntityMention.entity_id == item.entity_id)
            .filter(active_article_filter())
            .filter(_recent_article_filter(since))
            .order_by(date_column.desc())
            .limit(limit)
            .all()
        )
        return _filter_client_article_rows(rows)[:kept]

    if item.source_id:
        rows = (
            db.query(Article)
            .filter(Article.source_id == item.source_id)
            .filter(active_article_filter())
            .filter(_recent_article_filter(since))
            .order_by(date_column.desc())
            .limit(limit)
            .all()
        )
        return [(article, None, 1) for article in rows if is_client_usable_article(article)][:kept]

    condition = article_text_match(db, [item.value.strip()])
    if condition is None:
        return []
    rows = (
        db.query(Article)
        .filter(active_article_filter())
        .filter(_recent_article_filter(since))
        .filter(condition)
        .order_by(date_column.desc())
        .limit(limit)
        .all()
    )
    return [(article, None, 1) for article in rows if is_client_usable_article(article)][:kept]


def _recent_article_filter(since: datetime.datetime):
    """Use indexed date columns instead of filtering through SQL COALESCE."""
    return or_(
        Article.published_at >= since,
        and_(
            Article.published_at.is_(None),
            Article.fetched_at >= since,
        ),
        and_(
            Article.published_at.is_(None),
            Article.fetched_at.is_(None),
            Article.ingested_at >= since,
        ),
    )


def _filter_client_article_rows(
    rows: list[tuple[Article, Optional[float], int]]
) -> list[tuple[Article, Optional[float], int]]:
    return [row for row in rows if is_client_usable_article(row[0])]


def is_client_usable_article(article: Article) -> bool:
    """Keep non-article scraper pages out of client-facing packs and briefings."""
    if (article.quality_status or "active") == "excluded":
        return False
    if article.ingestion_method != "scrape":
        return True
    return not stored_article_quality_reasons(article)
