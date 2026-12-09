"""Application configuration loaded from environment variables."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )

    # Database
    database_url: str = ""

    # Production AI (optional). Anthropic remains supported for backwards compatibility.
    ai_provider: str = "anthropic"
    ai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    enable_ai_summaries: bool = False
    enable_ai_intelligence: bool = False
    # Bulk per-article summarisation, and the fallback for everything else.
    ai_model: str = "claude-haiku-5-5"
    # Client-facing work: response drafts, briefings, and chat answers.
    ai_response_model: str = "claude-opus-5-5"
    # How much of an article the summariser sends. News is written
    # lede-first, so the cap costs little quality and bounds the bill.
    ai_summary_input_chars: int = 12000
    # Effort for the per-article summaries. Summarising is not a
    # reasoning problem and thinking tokens bill as output.
    ai_bulk_effort: str = "low"
    # The line between "new" and "history". Articles published before
    # this date get the free extractive summary and never cost
    # anything; articles from it onward get the written one. Empty
    # means every article qualifies, which is what you do NOT want
    # with an archive in the same database -- a 2020 backfill would
    # walk through the pipeline and be summarised a million times.
    # Set it to the day you switch AI summaries on.
    ai_summaries_from: str = ""
    # What the backfill estimator assumes, so a cost figure can be
    # checked and corrected rather than argued about. Macedonian
    # Cyrillic runs denser than English; confirm with count_tokens.
    ai_summary_chars_per_token: float = 2.5
    ai_summary_output_tokens: int = 200
    ai_bulk_input_price: float = 0.10
    ai_bulk_output_price: float = 0.50
    ai_timeout_seconds: int = 45
    ai_max_output_tokens: int = 1400
    ai_grounding_required: bool = True

    # Evidence retrieval. Quality/source boosts never admit a lexical non-match.
    rag_minimum_score: float = 0.85
    rag_max_per_source: int = 4
    rag_max_evidence: int = 16

    # The free public weekly brief. One call a week, so this is the one
    # place a stronger model is affordable on a free product: roughly
    # 30k input tokens on Sonnet is about 10 cents a week.
    weekly_brief_model: str = "claude-sonnet-5-5"
    weekly_brief_max_output_tokens: int = 2400
    weekly_brief_effort: str = "medium"

    # Entity intelligence. The local models are measurably poor on
    # Macedonian (docs/DEMO_FINDINGS.md section 3), so a model may be
    # asked for candidates instead. Off by default: it costs money per
    # article, and nothing about the review gate changes when it is on.
    enable_llm_ner: bool = False
    llm_ner_model: str = "claude-haiku-5-5"
    # News is written lede-first and names cluster at the top, so the
    # cap costs little recall and bounds the bill per article.
    llm_ner_max_chars: int = 6000
    llm_ner_max_output_tokens: int = 2000
    # Listing names is not a reasoning problem and thinking bills as output.
    llm_ner_effort: str = "low"

    # The local spaCy models. Measured 9 December 2026 on all 90 gold
    # articles, holdout and calibration agreeing: spaCy earns its place
    # only while no model is answering, and costs dearly once one is.
    #
    #     arm                        holdout P/R    calibration P/R
    #     registry                   81.1 / 20.8    82.4 / 19.3
    #     registry + spaCy           54.9 / 43.1    53.0 / 44.0
    #     registry + spaCy + Haiku   65.3 / 75.7    62.3 / 71.7
    #     registry + Haiku           86.1 / 77.1    88.3 / 75.8
    #
    # Adding spaCy to the model arm costs ~23 points of precision and
    # *loses* recall, because `_resolve_type_conflicts` lets a spaCy
    # guess overwrite a correct model answer -- every disagreement in
    # the holdout was spaCy calling a person or an organisation a
    # location. So: on where there is no key, off where there is.
    # Default True, which is what every install did before the flag.
    enable_spacy_ner: bool = True

    # Publishing a model-found person without a human reading it first.
    # Measured 9 December 2026 across all 90 gold articles: of 141
    # person predictions, those carrying two or more name tokens were
    # 106 right and 0 wrong, while single-token ones were 34 right and
    # 1 wrong ('влен', a fragment). So the token count, not the type
    # alone, is what separates the safe ones.
    #
    # Off by default. Turning it on publishes names of real people on a
    # measurement rather than a reading, and the gold set those numbers
    # come from was labelled by a model and has never been checked by a
    # Macedonian speaker. Organisations (80% precision) and locations
    # (89%) are not eligible at any token count.
    auto_publish_model_persons: bool = False
    auto_publish_min_name_tokens: int = 2

    # Article category from the model that already reads every article.
    # The shipped TF-IDF categoriser was trained on labels an English
    # keyword list produced over Macedonian text; measured 9 Dec 2026 on
    # 40 random production articles it scored 3/40, which is chance for
    # ten categories, while reporting 0.71-0.95 confidence.
    enable_llm_categorizer: bool = False
    llm_categorizer_model: str = "claude-haiku-5-5"
    # News is lede-first and the category is settled in the opening, so
    # this is far smaller than the entity cap and costs proportionally.
    llm_categorizer_max_chars: int = 1200
    llm_categorizer_effort: str = "low"

    # How an entity is portrayed, from the model rather than VADER.
    # Measured 9 Dec 2026 on 45 production mentions: VADER found 0 of 6
    # negative and 1 of 6 positive, scoring 75.6% against the 73.3% that
    # answering "neutral" every time would score. One call per article
    # covers every entity in it.
    enable_llm_sentiment: bool = False
    llm_sentiment_model: str = "claude-haiku-5-5"
    llm_sentiment_max_chars_per_item: int = 400
    llm_sentiment_max_items: int = 40
    llm_sentiment_max_output_tokens: int = 1200
    llm_sentiment_effort: str = "low"

    # GLiNER is optional and runs locally when installed.
    enable_gliner_ner: bool = False
    gliner_model: str = "urchade/gliner_multi-v2.1"
    gliner_threshold: float = 0.62
    gliner_max_chars: int = 20000

    # Email
    smtp_enabled: bool = False
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    sender_email: str = "reports@yourdomain.com"

    # ── The free weekly brief, by email ──────────────────────────────
    #: Off until the owner has an SMTP account, a From address on a
    #: domain they control, and the identity line below filled in. A
    #: half-configured newsletter is worse than none: it mails people
    #: from an address that cannot receive their reply.
    brief_email_enabled: bool = False
    brief_email_from: Optional[str] = None
    brief_email_reply_to: Optional[str] = None
    #: Where the confirm and unsubscribe links point. The links are in
    #: somebody else's inbox, so this cannot be localhost.
    public_base_url: str = "http://localhost:5173"
    #: Who is sending this, in the footer of every message. A
    #: commercial mail has to identify its sender; "NewsIntel" is not
    #: an identification. A legal name and a postal address.
    brief_email_sender_identity: Optional[str] = None
    #: An address somebody typed into the form and never confirmed is
    #: personal data we have no basis to hold. It is deleted after this.
    brief_pending_expiry_hours: int = 72
    #: A pause between messages, so a shared SMTP account's per-minute
    #: limit does not turn into a half-sent list.
    brief_email_pause_seconds: float = 0.5

    # App
    app_env: str = "development"
    log_level: str = "INFO"
    default_country: str = "mk"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,http://localhost:3000,http://127.0.0.1:3000"
    token_expiry_hours: int = 12
    # Shorter for the accounts that hold a politician's attack list and
    # their unsent drafts. A stolen token is only worth what is left of
    # its life (docs/PRODUCT_DIRECTION.md gap C).
    privileged_token_expiry_hours: int = 2
    # Who must carry a second factor: staff always, and clients on the
    # plan sold to people under attack.
    require_second_factor_for_staff: bool = True
    require_second_factor_for_plans: str = "political_defense,campaign"
    # Connections are created on demand, so these are ceilings, not a
    # preallocation. The API caps its worker threads to their sum.
    db_pool_size: int = 20
    db_max_overflow: int = 10
    db_pool_timeout_seconds: int = 30
    login_max_attempts: int = 5
    login_window_minutes: int = 15
    seed_admin_email: str = "admin@newsintel.local"
    seed_admin_password: str = "ChangeMe123!"

    # Ingestion
    ingestion_interval_minutes: int = 15
    stop_after_consecutive_duplicates: int = 10
    max_articles_per_feed: int = 50
    scheduler_max_articles_per_source: int = 20
    article_retention_days: int = 90
    scrape_delay_seconds: float = 2.0
    # Turn off only for a source that has given written permission to crawl
    # against its robots.txt; the scraper obeys it everywhere by default.
    scrape_respect_robots: bool = True
    max_concurrent_requests: int = 5
    story_cluster_days: int = 30
    story_cluster_limit: int = 1500
    client_dashboard_cache_seconds: int = 300
    facebook_access_token: Optional[str] = None
    facebook_api_version: str = "v24.0"
    max_facebook_posts_per_page: int = 25

    # Paths
    base_dir: Path = Path(__file__).parent.parent
    countries_dir: Path = Path(__file__).parent / "countries"
    reports_dir: Path = Path(__file__).parent.parent / "reports"
    models_dir: Path = Path(__file__).parent.parent / "ml_models"

settings = Settings()

# Ensure directories exist
settings.reports_dir.mkdir(parents=True, exist_ok=True)
settings.models_dir.mkdir(parents=True, exist_ok=True)
(settings.base_dir / "data").mkdir(parents=True, exist_ok=True)

# Default database URL using absolute path
if not settings.database_url:
    db_path = settings.base_dir / "data" / "newsintel.db"
    settings.database_url = f"sqlite:///{db_path}"
