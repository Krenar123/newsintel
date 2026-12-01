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
from typing import Iterable, Optional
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
from src.search.watchlist_matching import watchlist_terms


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
    short = len(content.split()) < min_word_count
    # The check names what is wrong -- homepage_title, bad_title_pattern,
    # low_unique_word_count -- and this threw the name away and wrote
    # "content_quality" instead. The operator queue exists so somebody
    # can decide approve or exclude, and seven captures of one portal's
    # homepage and a thin but real report arrived in it reading
    # identically, with the one fact that separates them discarded.
    quality_error = ArticleScraper._content_quality_error(
        title=title,
        content=content,
        canonical_url=url,
        published_at=article.published_at,
        min_word_count=min_word_count,
        min_unique_words=min_unique_words,
    )
    if quality_error:
        reasons.append(quality_error)
    # The length check above and the quality check's own first test
    # use the same threshold, so saying both is saying it twice.
    if short and "low_word_count" not in reasons:
        reasons.append("short_content")
    return sorted(set(reasons))


def matching_watchlist_articles(
    db: Session,
    client: Client,
    watchlist: list[ClientWatchlistItem],
    since: datetime.datetime,
    limit: int = 20,
    until: Optional[datetime.datetime] = None,
    also_matching: Optional[Iterable[str]] = None,
) -> list[Article]:
    """Find recent articles/posts matching a client's tracked items.

    ``until`` closes the window at the top, so the same matcher can
    count the period before this one -- which is what turns a tile
    reading "9 mentions" into one that says whether nine is a lot.

    ``also_matching`` narrows the result to articles that carry one of
    these words as well. The rows come back newest first and ``limit``
    cuts the oldest off, which is right for a dashboard and wrong for a
    question: a client watching a party in a busy month matched 744
    articles over thirty days, and the newest hundred and twenty of them
    covered the last three hours. Everything older was unreachable, so
    asking about a bank failure from a fortnight ago searched one
    evening of unrelated coverage. Narrowing first makes the hundred and
    twenty the ones the question is about.
    """
    if not watchlist:
        return []

    date_column = func.coalesce(
        Article.published_at, Article.fetched_at, Article.ingested_at
    )
    recent_condition = recent_article_window(db, since, until)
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
    # One condition per item, OR-ing that item's alternatives. A value
    # may list several names for the same thing; see
    # src.search.watchlist_matching for why, and for what a value means
    # everywhere else that reads one.
    #
    # An ENTITY or OPPONENT item matches by its registry id *and* by its
    # text, not by whichever it happens to have. Two measurements on the
    # processed corpus say why, and they say opposite things:
    #
    #   "Христијан Мицкоски"   text 95   registry id 116
    #   "Венко Филипче"        text 29   registry id  22
    #
    # The id finds twenty-one articles the text misses for the first --
    # inflected, capitalised, named only in the body. The text finds ten
    # the id misses for the second, every one of them Albanian and
    # spelling him "Filipçe": those mentions hang off separate
    # needs_review rows whose stored canonical_name predates the
    # Albanian fold, so they can never merge with the approved one.
    # Resolving a name must therefore never *replace* its text: a client
    # watching a name can only see more than they saw yesterday, never
    # less, whatever state the entity table is in.
    #
    # Before any of this an unresolved entity item contributed no
    # condition at all and matched nothing, silently, while the risk
    # panel beside it counted its articles by text.
    keyword_terms = [
        watchlist_terms(item.value) for item in watchlist
        if item.value and item.item_type in (
            WatchlistItemType.KEYWORD,
            WatchlistItemType.TOPIC,
            WatchlistItemType.FACEBOOK_PAGE,
            WatchlistItemType.ENTITY,
            WatchlistItemType.OPPONENT,
        )
    ]

    if entity_ids:
        mentioned_articles = select(EntityMention.article_id).where(
            EntityMention.entity_id.in_(entity_ids)
        )
        conditions.append(Article.id.in_(mentioned_articles))
    if source_ids:
        conditions.append(Article.source_id.in_(source_ids))
    for terms in keyword_terms:
        condition = article_text_match(db, terms)
        if condition is not None:
            conditions.append(condition)

    if not conditions:
        return []

    narrowing = article_text_match(db, list(also_matching)) if also_matching else None
    if also_matching and narrowing is None:
        # Words were asked for and none of them is usable. Returning the
        # newest articles instead would answer a question nobody asked.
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

    if narrowing is not None:
        query = query.filter(narrowing)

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
    until: Optional[datetime.datetime] = None,
) -> list[tuple[Article, Optional[float], int]]:
    """Matched articles, newest first.

    ``limit`` bounds the SQL read and half of it bounds what survives the
    client-usability filter, which is the shape the dashboard has always had.
    A precedent search asks for a deeper sample over a much longer window.

    ``until`` closes the window at the top. Callers comparing one period
    against the one before it used to ask for both at once and count the
    older half in Python, which the limit silently truncated: a busy
    account filled the whole read with this week's articles and was
    reported as having had nothing the week before.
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
            .filter(recent_article_window(db, since, until))
            .order_by(date_column.desc())
            .limit(limit)
            .all()
        )
        # And whatever the text still catches that the registry has not
        # learned. Same reasoning as the entity branch of
        # `matching_watchlist_articles` above, and the same rule: the
        # two functions in this module answer "what matches this item"
        # the same way or the dashboard disagrees with the panel beside
        # it.
        condition = article_text_match(db, watchlist_terms(item.value))
        if condition is not None:
            seen = {article.id for article, _, _ in rows}
            extra = (
                db.query(Article)
                .filter(active_article_filter())
                .filter(recent_article_window(db, since, until))
                .filter(condition)
                .order_by(date_column.desc())
                .limit(limit)
                .all()
            )
            rows = rows + [
                (article, None, 1) for article in extra if article.id not in seen
            ]
            rows.sort(
                key=lambda row: (
                    row[0].published_at or row[0].fetched_at or row[0].ingested_at
                    or datetime.datetime.min
                ),
                reverse=True,
            )
        return _filter_client_article_rows(rows)[:kept]

    if item.source_id:
        rows = (
            db.query(Article)
            .filter(Article.source_id == item.source_id)
            .filter(active_article_filter())
            .filter(recent_article_window(db, since, until))
            .order_by(date_column.desc())
            .limit(limit)
            .all()
        )
        return [(article, None, 1) for article in rows if is_client_usable_article(article)][:kept]

    condition = article_text_match(db, watchlist_terms(item.value))
    if condition is None:
        return []
    rows = (
        db.query(Article)
        .filter(active_article_filter())
        .filter(recent_article_window(db, since, until))
        .filter(condition)
        .order_by(date_column.desc())
        .limit(limit)
        .all()
    )
    return [(article, None, 1) for article in rows if is_client_usable_article(article)][:kept]


def recent_article_window(db, since, until=None):
    """The coverage window, on whichever database this is.

    PostgreSQL gets a COALESCE over the three date columns; SQLite
    gets the same thing expanded so the indexes are used. They are
    meant to select exactly the same rows.

    This used to be written inline at the one call site that needed
    the PostgreSQL form, which meant the two dialects' definitions
    of "the last thirty days" lived in different places and nothing
    compared them. `tests/test_dialect_parity.py` compares them now,
    and it can only do that because they are both reached through
    here -- a test that restates the query instead of calling it
    passes whatever the query does.
    """
    if db.get_bind().dialect.name == "postgresql":
        date_column = func.coalesce(
            Article.published_at, Article.fetched_at, Article.ingested_at
        )
        if until is None:
            return date_column >= since
        return and_(date_column >= since, date_column < until)
    return _recent_article_filter(since, until)


def _recent_article_filter(
    since: datetime.datetime,
    until: Optional[datetime.datetime] = None,
):
    """Use indexed date columns instead of filtering through SQL COALESCE."""

    def window(column):
        if until is None:
            return column >= since
        return and_(column >= since, column < until)

    return or_(
        window(Article.published_at),
        and_(
            Article.published_at.is_(None),
            window(Article.fetched_at),
        ),
        and_(
            Article.published_at.is_(None),
            Article.fetched_at.is_(None),
            window(Article.ingested_at),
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
