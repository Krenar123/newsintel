"""
Processing Pipeline — Orchestrates the full article processing workflow.

For each unprocessed article:
  1. Summarize (extractive, free)
  2. Categorize (keyword/ML, free)
  3. Extract entities (spaCy NER, free)
  4. Store results in database
  5. Optionally generate AI summary (paid)

All core processing is local and free. Claude API is only called
when explicitly enabled for premium summaries.
"""

import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session
from sqlalchemy import or_
import structlog

from config import settings
from src.clock import utc_now
from src.models.database import (
    Article, Summary, Entity, EntityMention, ArticleCategory,
    Source, SummaryType, EntityType,
)
from src.processing.summarizer import Summarizer
from src.processing.categorizer import Categorizer
from src.processing.entities import EntityExtractor
from src.processing.entity_persistence import get_or_create_extracted_entity
from src.processing.sentiment import SentimentAnalyzer
from src.processing.llm_sentiment import LLMSentimentAnalyzer
from src.processing.alerts import AlertEngine, NotificationDispatcher
from src.ingestion.rss_fetcher import RawArticle, normalize_url
from src.search.normalization import search_blob

logger = structlog.get_logger()


class ProcessingPipeline:
    """
    Full article processing pipeline.

    Coordinates summarization, categorization, and entity extraction
    for each article. Handles database storage and deduplication.
    """

    def __init__(
        self,
        session: Session,
        enable_ai: bool = False,
        api_key: Optional[str] = None,
        model_path: Optional[Path] = None,
        languages: list[str] = None,
    ):
        self.session = session
        self.enable_ai = enable_ai
        self.summarizer = Summarizer(enable_ai=enable_ai, api_key=api_key)
        self.categorizer = Categorizer(
            model_path=model_path / "categorizer.pkl" if model_path else None
        )
        self.entity_extractor = EntityExtractor(languages=languages or ["en"])
        self.sentiment_analyzer = SentimentAnalyzer()
        # Fail-closed on its own; VADER stays as the fallback.
        self.llm_sentiment = LLMSentimentAnalyzer()
        self.alert_engine = AlertEngine(session)

    # ------------------------------------------------------------------
    # Ingestion: Raw articles → database
    # ------------------------------------------------------------------

    def ingest_articles(
        self,
        raw_articles: list[RawArticle],
        stop_after_consecutive_duplicates: Optional[int] = None,
    ) -> dict:
        """
        Ingest raw articles into the database.

        Handles deduplication via content hash. Returns stats.
        """
        stats = {
            "total": len(raw_articles),
            "checked": 0,
            "new": 0,
            "duplicate": 0,
            "duplicate_fuzzy": 0,
            "error": 0,
            "duplicate_streak": 0,
            "stopped_early": False,
        }
        duplicate_streak = 0

        for raw in raw_articles:
            try:
                stats["checked"] += 1
                raw.url = normalize_url(raw.url)
                raw.compute_hash()
                # Check for duplicate by URL/hash first, then same-source fuzzy title.
                existing = self._find_duplicate_article(raw)
                if existing:
                    if existing == "fuzzy":
                        stats["duplicate_fuzzy"] += 1
                    else:
                        stats["duplicate"] += 1
                    duplicate_streak += 1
                    stats["duplicate_streak"] = duplicate_streak
                    if (
                        stop_after_consecutive_duplicates
                        and duplicate_streak >= stop_after_consecutive_duplicates
                    ):
                        stats["stopped_early"] = True
                        break
                    continue

                # Find or create source
                source = self._get_or_create_source(raw)

                # Create article record
                article = Article(
                    source_id=source.id,
                    url=raw.url,
                    title=raw.title,
                    content=raw.content,
                    search_text=search_blob(raw.title, raw.content, raw.author),
                    author=raw.author,
                    language=raw.language,
                    published_at=raw.published_at,
                    fetched_at=raw.fetched_at,
                    word_count=len(raw.content.split()) if raw.content else 0,
                    content_hash=raw.content_hash,
                    raw_html=raw.raw_html,
                    image_url=raw.image_url,
                    ingestion_method=raw.ingestion_method,
                    platform=raw.platform,
                    external_id=raw.external_id,
                    platform_account_id=raw.platform_account_id,
                    platform_account_name=raw.platform_account_name,
                    is_processed=False,
                )
                self.session.add(article)
                self.session.flush()  # get article.id
                source.last_fetched_at = raw.fetched_at
                stats["new"] += 1
                duplicate_streak = 0
                stats["duplicate_streak"] = 0

            except Exception as e:
                logger.error(
                    "ingest_error", url=raw.url, error=str(e)
                )
                stats["error"] += 1
                duplicate_streak = 0
                stats["duplicate_streak"] = 0
                self.session.rollback()

        self.session.commit()
        logger.info("ingestion_complete", **stats)
        return stats

    # ------------------------------------------------------------------
    # Processing: Summarize + Categorize + Extract entities
    # ------------------------------------------------------------------

    def process_unprocessed(
        self,
        batch_size: int = 100,
        translate_to: Optional[str] = None,
    ) -> dict:
        """
        Process all unprocessed articles in the database.

        For each article:
          1. Generate extractive summary (free)
          2. Categorize (keyword/ML, free)
          3. Extract entities (spaCy, free)
          4. Optionally generate AI summary
        """
        articles = (
            self.session.query(Article)
            .filter(Article.is_processed == False)
            .filter(or_(Article.quality_status == None, Article.quality_status != "excluded"))
            .order_by(Article.ingested_at.desc())
            .limit(batch_size)
            .all()
        )

        stats = {"processed": 0, "errors": 0}
        logger.info("processing_batch", count=len(articles))

        for article in articles:
            # Commit per article, inside the guard, so that one bad
            # article costs one article.
            #
            # This used to commit *after* the try/except. A failure
            # during flush leaves the session in a rolled-back state
            # where every further statement raises PendingRollbackError
            # -- so the recovery path itself threw, outside the except,
            # and took the whole batch with it. On 4 December 2026 one
            # over-long Macedonian sentence stopped 200 articles a
            # cycle from being processed, and the live deployment sat
            # at 14 of 1002 done.
            article_id = article.id
            try:
                self._process_single(article, translate_to)
                article.is_processed = True
                # A retry that works must stop the article reporting the
                # failure it no longer has. All 31 articles that died on
                # uq_article_category succeeded on the next pass and kept
                # their old error text, so every count of "articles with
                # errors" read 31 while the true number was 0.
                article.processing_error = None
                self.session.commit()
                stats["processed"] += 1
            except Exception as error:
                self.session.rollback()
                logger.error(
                    "processing_error",
                    article_id=article_id,
                    error=str(error),
                )
                stats["errors"] += 1
                try:
                    # After the rollback the instance is expired, so
                    # this reloads it; `processing_error` is Text and
                    # cannot overflow in turn.
                    article.processing_error = str(error)
                    self.session.commit()
                except Exception as record_error:
                    self.session.rollback()
                    logger.error(
                        "processing_error_unrecordable",
                        article_id=article_id,
                        error=str(record_error),
                    )

        logger.info("processing_complete", **stats)

        # 5. Evaluate alerts against newly processed articles
        if stats["processed"] > 0:
            try:
                alert_results = self.alert_engine.evaluate_all()
                triggered = [r for r in alert_results if r.triggered]
                if triggered:
                    logger.info(
                        "alerts_triggered",
                        count=len(triggered),
                        names=[r.alert_name for r in triggered],
                    )
                stats["alerts_triggered"] = len(triggered)
            except Exception as e:
                logger.error("alert_evaluation_failed", error=str(e))
                stats["alerts_triggered"] = 0

        return stats

    def pending_unprocessed(self) -> int:
        """How many stored articles the pipeline has never read.

        The same filter `process_unprocessed` selects on, so the two
        can never disagree about what is waiting.
        """
        return (
            self.session.query(Article)
            .filter(Article.is_processed == False)  # noqa: E712
            .filter(or_(
                Article.quality_status == None,  # noqa: E711
                Article.quality_status != "excluded",
            ))
            .count()
        )

    def drain_unprocessed(
        self,
        batch_size: int = 200,
        max_batches: int = 5,
        translate_to: Optional[str] = None,
    ) -> dict:
        """Process the backlog in batches, and say what is still waiting.

        `process_unprocessed` reads one batch. A caller that runs it
        once and prints its count has reported a success for the batch
        while leaving the rest of the corpus unread -- which is how the
        corpus the three eval sets were scored against came to be 100
        articles processed out of 1,578, with every operator signal
        green. The ordering makes it worse: the batch is the *newest*
        articles, so a standing backlog is the oldest ones, and they
        are never reached at all.

        `remaining` is counted after the last batch, so a caller can
        refuse to say "done" over a backlog.
        """
        totals = {"processed": 0, "errors": 0, "batches": 0, "remaining": 0}
        for _ in range(max(1, max_batches)):
            stats = self.process_unprocessed(
                batch_size=batch_size, translate_to=translate_to
            )
            totals["processed"] += stats.get("processed", 0)
            totals["errors"] += stats.get("errors", 0)
            totals["batches"] += 1
            if stats.get("processed", 0) + stats.get("errors", 0) < batch_size:
                break
        totals["remaining"] = self.pending_unprocessed()
        return totals

    def wants_ai_summary(self, article: Article) -> bool:
        """Whether this article is new enough to be worth summarising.

        The written summary is for coverage a client might actually
        read. History is ingested to be searched, and search runs on
        the stored text, the entities and the clusters -- none of
        which cost anything. Without this line a backfill would walk
        through the same pipeline and buy a summary for every article
        of the last several years.
        """
        if not self.enable_ai:
            return False
        cutoff = (settings.ai_summaries_from or "").strip()
        if not cutoff:
            return True
        try:
            boundary = datetime.datetime.fromisoformat(cutoff)
        except ValueError:
            logger.warning("ai_summaries_from_unparseable", value=cutoff)
            return False
        if boundary.tzinfo is not None:
            # Stored timestamps are naive UTC (see src/clock.py), and
            # comparing them against an aware value raises rather than
            # being wrong quietly. Read an offset as UTC.
            boundary = boundary.astimezone(datetime.UTC).replace(tzinfo=None)
        published = article.published_at or article.fetched_at or article.ingested_at
        if published is None:
            # No date to judge by. Treat it as history rather than
            # spend on it; the extractive summary still gets written.
            return False
        return published >= boundary

    def _clear_derived_rows(self, article_id: int) -> None:
        """Remove what a previous run of this article left behind.

        `_process_single` adds rows rather than replacing them, so an
        article could only ever be processed once. Reprocessing the
        corpus -- after an extractor change, which is the whole reason
        the switch exists -- hit `uq_article_category` on the first
        article that already had a category and failed 31 of 50 before
        this existed. The failure was not even about the thing that had
        changed: entity extraction was working fine.

        Only rows derived from this article, and only the ones a run
        recreates. Cluster membership is not here: clustering is a
        cross-article decision that the clusterer owns, and deleting
        one article's row would corrupt the rest of its cluster.
        """
        self.session.query(Summary).filter(
            Summary.article_id == article_id
        ).delete(synchronize_session=False)
        self.session.query(ArticleCategory).filter(
            ArticleCategory.article_id == article_id
        ).delete(synchronize_session=False)
        # `entity.total_mentions` is a counter the run increments and
        # nothing ever decrements, so deleting these rows without
        # giving the count back would inflate every entity by one
        # article's worth on each pass. Nothing would notice: the
        # number only ever grows, and a politician who looks more
        # mentioned than they are is a plausible-looking lie.
        doomed = self.session.query(EntityMention).filter(
            EntityMention.article_id == article_id
        ).all()
        for mention in doomed:
            entity = self.session.get(Entity, mention.entity_id)
            if entity is not None:
                entity.total_mentions = max(
                    0, (entity.total_mentions or 0) - (mention.mention_count or 0)
                )
            self.session.delete(mention)
        # So the inserts that follow cannot trip over rows that are
        # deleted but not yet flushed.
        self.session.flush()

    def _process_single(
        self, article: Article, translate_to: Optional[str] = None
    ):
        """Process a single article through the full pipeline."""
        text = article.content or ""
        if not text:
            return

        self._clear_derived_rows(article.id)

        # 1. Summary. Extractive is free and always available; new
        #    articles additionally get the written one.
        summary_result = self.summarizer.summarize(
            text=text,
            language=article.language,
            sentence_count=3,
            article_title=article.title,
            translate_to=translate_to,
            prefer_ai=self.wants_ai_summary(article),
        )

        summary = Summary(
            article_id=article.id,
            summary_type=SummaryType(summary_result.summary_type),
            text=summary_result.text,
            language=summary_result.output_language,
            sentence_count=summary_result.sentence_count,
        )
        self.session.add(summary)

        # 2. Categorize
        cat_result = self.categorizer.categorize(text, article.title)

        # Primary category
        primary_cat = ArticleCategory(
            article_id=article.id,
            category=cat_result.category,
            confidence=cat_result.confidence,
            is_primary=True,
        )
        self.session.add(primary_cat)

        # Secondary categories (confidence > 0.15)
        for cat_name, score in cat_result.all_scores.items():
            if cat_name != cat_result.category and score > 0.15:
                secondary = ArticleCategory(
                    article_id=article.id,
                    category=cat_name,
                    confidence=score,
                    is_primary=False,
                )
                self.session.add(secondary)

        # 3. Extract entities
        ner_result = self.entity_extractor.extract(
            text=text, language=article.language
        )

        pending: list[tuple] = []
        for extracted in ner_result.entities:
            entity = self._get_or_create_entity(extracted)

            # Create mention link
            mention = EntityMention(
                entity_id=entity.id,
                article_id=article.id,
                mention_count=extracted.mention_count,
                context_snippet=(
                    extracted.context_snippets[0]
                    if extracted.context_snippets
                    else None
                ),
            )
            self.session.add(mention)

            # Update entity stats
            entity.total_mentions += extracted.mention_count
            entity.last_seen_at = utc_now()

            pending.append((extracted, mention))

        # 4. Sentiment, for every entity in this article at once.
        self._score_sentiment(pending, language=article.language)

        self.session.flush()

    def _score_sentiment(self, pending: list[tuple], *, language: str) -> None:
        """How each entity is portrayed, in one call for the article.

        VADER is an English lexicon and this corpus is 99.6% Macedonian
        and Albanian, so it returned 0.0 for nearly everything.
        Measured 9 December 2026 on 45 production mentions it found
        **0 of 6 negative**; the model finds 6 of 6 with no false
        positives, for $0.02 per 1,000 mentions. Negative recall is the
        number this product lives on -- alerts fire on it, the search
        filters on it, and risk scoring reads it.

        It also passes the entity name, which the VADER path never did:
        scoring the shared context meant that in "X criticised Y", X
        and Y got an identical score, so no analyser on that call could
        have told the attacker from the attacked.

        Falls back to VADER per mention when the model is off or the
        call fails, rather than leaving the score null.
        """
        scored: set[int] = set()
        items = [
            (extracted.name, " ".join(extracted.context_snippets))
            for extracted, _ in pending
            if extracted.context_snippets
        ]
        index_of = [
            position for position, (extracted, _) in enumerate(pending)
            if extracted.context_snippets
        ]

        analyzer = getattr(self, "llm_sentiment", None)
        if items and analyzer is not None and analyzer.available:
            batch = analyzer.score_many(items)
            if batch.ok:
                for item_index, position in enumerate(index_of):
                    score = batch.score_for(item_index)
                    if score is not None:
                        pending[position][1].sentiment_score = score
                        scored.add(position)
            else:
                logger.warning(
                    "llm_sentiment_unavailable_falling_back", reason=batch.reason
                )

        for position, (extracted, mention) in enumerate(pending):
            if position in scored or not extracted.context_snippets:
                continue
            mention.sentiment_score = self.sentiment_analyzer.score_text(
                " ".join(extracted.context_snippets), language=language
            ).compound

    # ------------------------------------------------------------------
    # Helper: Source management
    # ------------------------------------------------------------------

    def _get_or_create_source(self, raw: RawArticle) -> Source:
        """Find existing source or create a new one."""
        source = (
            self.session.query(Source)
            .filter(Source.url == raw.source_url)
            .first()
        )
        if not source:
            source = Source(
                name=raw.source_name,
                url=raw.source_url,
                country_code=raw.source_country_code,
                language=raw.language,
                reliability_score=raw.source_reliability_score,
                source_type=raw.source_type,
                political_leaning=raw.source_political_leaning,
                ownership=raw.source_ownership,
            )
            self.session.add(source)
            self.session.flush()
        else:
            source.country_code = raw.source_country_code or source.country_code
            source.source_type = raw.source_type or source.source_type
            source.reliability_score = raw.source_reliability_score
            source.political_leaning = raw.source_political_leaning or source.political_leaning
            source.ownership = raw.source_ownership or source.ownership
        return source

    def _find_duplicate_article(self, raw: RawArticle):
        """Return an existing article or 'fuzzy' when raw appears duplicate."""
        existing = (
            self.session.query(Article)
            .filter(
                (Article.url == raw.url)
                | (Article.content_hash == raw.content_hash)
            )
            .first()
        )
        if existing:
            return existing

        if raw.platform and raw.external_id:
            existing = (
                self.session.query(Article)
                .filter(
                    Article.platform == raw.platform,
                    Article.external_id == raw.external_id,
                )
                .first()
            )
            if existing:
                return existing
            # A record that carries its source's own id has exact identity,
            # so the fuzzy title heuristic below can only produce false
            # positives on it. It did: parliament puts the same question to
            # three different ministers -- three distinct parliamentary acts
            # with three distinct ids -- and the heuristic threw two of them
            # away. Worse, it compares against a window of recent articles,
            # so which ones it threw away changed between runs and a second
            # run of the same data kept storing a few more.
            #
            # Feeds without an id (RSS, scraped pages) are untouched by this
            # and still get the heuristic, which is what it was written for.
            return None

        source = (
            self.session.query(Source)
            .filter(Source.url == raw.source_url)
            .first()
        )
        if not source or not raw.title:
            return None

        since = (raw.published_at or raw.fetched_at) - datetime.timedelta(days=7)
        candidates = (
            self.session.query(Article)
            .filter(
                Article.source_id == source.id,
                ((Article.published_at != None) & (Article.published_at >= since))
                | ((Article.fetched_at != None) & (Article.fetched_at >= since)),
            )
            .order_by(Article.fetched_at.desc())
            .limit(50)
            .all()
        )
        raw_title = self._normalize_title(raw.title)
        raw_content = self._normalize_title((raw.content or "")[:800])

        for article in candidates:
            title_score = SequenceMatcher(
                None, raw_title, self._normalize_title(article.title)
            ).ratio()
            if title_score >= 0.92:
                return "fuzzy"

            if raw_content and article.content:
                content_score = SequenceMatcher(
                    None,
                    raw_content,
                    self._normalize_title(article.content[:800]),
                ).ratio()
                if title_score >= 0.82 and content_score >= 0.75:
                    return "fuzzy"

        return None

    @staticmethod
    def _normalize_title(value: str) -> str:
        return " ".join(
            "".join(ch.lower() if ch.isalnum() else " " for ch in value).split()
        )

    # ------------------------------------------------------------------
    # Helper: Entity deduplication
    # ------------------------------------------------------------------

    def _get_or_create_entity(self, extracted) -> Entity:
        """Find existing entity or create a new one (deduplicated)."""
        return get_or_create_extracted_entity(self.session, extracted)

    # ------------------------------------------------------------------
    # Training: Build ML categorizer from accumulated data
    # ------------------------------------------------------------------

    def train_categorizer(self, min_samples: int = 100) -> Optional[dict]:
        """
        Train the ML categorizer on articles that have been keyword-categorized.

        Call this once you have enough data (500+ articles recommended).
        """
        results = (
            self.session.query(
                Article.title, Article.content, ArticleCategory.category
            )
            .join(ArticleCategory)
            .filter(ArticleCategory.is_primary == True)
            .filter(ArticleCategory.confidence > 0.3)
            .all()
        )

        if len(results) < min_samples:
            logger.warning(
                "insufficient_training_data",
                count=len(results),
                required=min_samples,
            )
            return None

        texts = [f"{r[0]} {r[1]}" for r in results]
        labels = [r[2] for r in results]

        return self.categorizer.train_model(texts, labels)
