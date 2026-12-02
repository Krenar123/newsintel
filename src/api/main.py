"""
FastAPI Application — REST API for NewsIntel.

Provides endpoints for:
  - Article listing and search
  - Entity lookup and trending
  - Report generation
  - Subscription management
  - Ingestion triggers
"""

import functools
import datetime
import hashlib
import html
import hmac
import json
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Iterable, Optional
from contextlib import asynccontextmanager
from urllib.parse import quote, urlparse

import anyio.to_thread
import yaml
from fastapi import (
    FastAPI, Query, HTTPException, Depends, BackgroundTasks, Header, Request,
    Response,
)
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, desc, case, select, or_, and_, union_all, text
from sqlalchemy import inspect as sqlalchemy_inspect

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory as AlembicScriptDirectory
from config import settings
from src.intelligence.triage import build_agency_triage, runs_an_agency_desk
from src.intelligence.figure_changes import build_attack_change_report, defends_one_name
from src.intelligence.press_questions import build_press_questions
from src.intelligence.entity_history import build_entity_history
from src.operations.backup import (
    BackupError,
    backup_status,
    create_sqlite_backup,
    is_structurally_sound,
    restorable_summary,
    verify_backup,
)
from src.intelligence.legal_demand import build_legal_priorities
from src.intelligence.situation import build_brief_summary, build_situation_summary
from src.intelligence.review_backlog import SHAKY_CONFIDENCE, build_attack_review_backlog
from src.intelligence.verification import (
    INDEPENDENT_GAP_MINUTES,
    independently_carried,
    build_verification_desk,
    does_own_reporting,
)
from src.intelligence import offices, precedent, weekly_brief, weekly_brief_text
from src.delivery import brief_email
from src.intelligence.digest import (
    build_reader_digest,
    is_general_reader,
    story_reach,
)
from src.intelligence.response_pack import build_response_pack
from src.operations.schema_repair import inspect_drift
from src import phrasebook
from src.api import qrcode_svg
from src.onboarding import first_brief
from src.onboarding import invitations as onboarding
from src.search import watchlist_resolution
from src.search.client_articles import (
    active_article_filter,
    articles_for_watchlist_item,
    is_client_usable_article,
    matching_watchlist_articles,
    stored_article_quality_reasons,
)
from src.intelligence.grounding import (
    assess_briefing_confidence,
    build_citation_pack,
    build_claim_support_matrix,
    build_claims_to_verify,
    build_evidence_brief,
    build_grounding_contract,
    claim_has_legal_trigger,
    claim_matrix_do_not_say,
    claim_matrix_verification_notes,
)
from src.intelligence.legal_context import (
    allegation_research_notes,
    macedonian_legal_context,
)
from src.search.terms import briefing_terms
from src.intelligence.drafting import (
    party_briefing_strategy,
    party_draft_outputs,
    response_draft_version,
)
from src.clock import utc_now
from src.models.database import (
    ClientInvitation, EntityRequest, EntityRequestStatus, InvitationStatus,
    LoginAttempt,
    get_engine, get_session_factory, create_all_tables,
    Article, Summary, Entity, EntityMention, EntityRole,
    ArticleCategory as ArticleCategoryModel,
    Source, Subscription, Report, SummaryType, EntityType,
    SubscriptionFrequency, ReportFormat,
    Client, ClientWatchlistItem, ClientType, ClientDataAccess,
    SubscriptionPlan, WatchlistItemType,
    ClientDashboardCache,
    FacebookPageMonitor, ClientIncident, ClientIncidentEvidence, IncidentStatus,
    ClientEntitlement,
    AttackReview,
    User, AuthToken, UserRole, LegalDocument, LegalSourceStatus, LegalReview,
    LegalReviewAssignment,
    IngestionRun, IngestionSourceStat, EntityStatus,
    StoryCluster, StoryClusterArticle, SavedBriefing, SavedSearch,
    BriefSubscriber, BriefSubscriberStatus,
    ChatConversation, ChatMessage,
)
from src.search.engine import SearchEngine, SearchFilters
from src.search.normalization import search_blob, search_variants
from src.search.predicates import (
    article_text_match,
    client_publishable_entity_filter,
    entity_text_match,
    is_client_publishable_entity,
)
from src.search.watchlist_matching import (
    MAX_ALTERNATIVES,
    text_matches_terms,
    too_many_alternatives,
    watchlist_terms,
)
from src.billing import entitlements
from src.processing.pipeline import ProcessingPipeline
from src.ingestion.rss_fetcher import RSSFetcher
from src.ingestion.source_status import (
    SETTLED_STATUSES as SETTLED_SOURCE_STATUSES,
    source_status as classify_source_status,
)
from src.ingestion.scraper import ArticleScraper
from src.ingestion.facebook_fetcher import FacebookPageFetcher
from src.delivery.pdf_report import PDFReportGenerator, ReportConfig
from src.delivery.incident_report import IncidentReportGenerator
from src.delivery.briefing_export import BriefingExportGenerator
from src.i18n import language_name
from src.processing.alerts import (
    Alert, AlertNotification, AlertChannel, AlertType,
    AlertEngine, NotificationDispatcher,
)
from src.processing.sentiment import SentimentAnalyzer
from src.api.schemas import (
    BriefSubscribeRequest,
    ClientTypeChoice, EntityRequestCreate, EntityRequestDecision,
    EntityRequestResponse, InvitationCreate, InvitationIssued,
    InvitationPreview, InvitationResponse, OnboardingAccept, OnboardingResult,
    ArticleResponse, ArticleListResponse, ArticleSummary, ArticleEntity,
    ArticleCategory, EntityResponse, EntityDetailResponse, EntityArticle,
    EntityBulkReview, EntityBulkReviewResult, ReviewCandidate, ReviewQueue,
    TrendingEntity, CategoryStats, SourceUpdate, ReportRequest, ReportResponse, ReportListItem,
    SavedBriefingCreate, SavedBriefingUpdate, SavedBriefingResponse,
    SubscriptionCreate, SubscriptionResponse, SearchQuery,
    SavedSearchCreate, SavedSearchUpdate, SavedSearchResponse,
    IngestResponse, ProcessResponse, CountryResponse,
    ClientCreate, ClientResponse, WatchlistItemCreate, WatchlistItemResponse,
    ClientEntitlementsResponse, EntitlementGrantRequest, EntitlementResponse,
    IdentityVerificationRequest, IdentityVerificationResponse,
    ClientDashboardResponse, ClientDailyBriefResponse, ClientUsageResponse,
    AgencyTriageResponse,
    AttackChangeReportResponse,
    VerificationDeskResponse,
    ClientChatRequest, ClientChatResponse,
    TotpSetupResponse, TotpCodeRequest,
    ClientAccessEntry, ClientAccessLog,
    ClientChatConversationResponse, ClientChatTurnResponse,
    FacebookPageMonitorCreate, FacebookPageMonitorResponse,
    PartyBriefingRequest, PartyBriefingResponse,
    ResponsePackResponse, IncidentCreate, IncidentUpdate, IncidentResponse,
    EvidenceCreate, EvidenceResponse,
    UserCreate, UserResponse, LoginRequest, LoginResponse,
    LegalDocumentCreate, LegalDocumentUpdate, LegalDocumentResponse,
    LegalReviewCreate, LegalReviewResponse,
    LegalReviewAssignmentCreate, LegalReviewAssignmentResponse,
    EntityReviewUpdate, EntityMergeRequest,
    EntityLexiconAddRequest,
    ArticleQualityReviewUpdate,
    AttackReviewUpdate,
    PoliticalRiskResponse, AlertCreate, RiskAlertSuggestionCreate,
)
from src.processing.entities import (
    corrected_entity_type, is_likely_entity_name, ner_model_report, EntityExtractor,
)
from src.processing.entity_registry import (
    EntityRegistry, alias_value, canonicalize, load_country_registry,
)
from src.processing.story_clustering import StoryClusterer
from src.processing.risk_scoring import PoliticalRiskScorer
from src.processing.attack_analysis import (
    CATEGORY_TERMS,
    analyze_attack_text,
    detect_attack_categories,
)
from src.intelligence.grounded_ai import (
    GroundedAI,
    grounded_work_product_generation,
    output_language_instruction,
)
from src.intelligence.retrieval import (
    RetrievalDocument,
    RetrievalOutcome,
    query_terms,
    rank_documents,
)
from src.api import totp
from src.api.access_log import AccessLogMiddleware
from src.api.client_audit import ClientAccessAuditMiddleware
from src.logging_config import configure_logging

import structlog

configure_logging(settings.log_level, json_logs=settings.app_env.lower() in {"production", "prod"})
logger = structlog.get_logger()

# Opening every backup on a listing has a cost, so only the recent
# ones are checked; older files are still listed by the glob below.
BACKUP_LISTING_LIMIT = 20

# How far back demand for a legal area is counted.
LEGAL_DEMAND_WINDOW_DAYS = 30

REQUIRED_LEGAL_COVERAGE = [
    {
        "key": "constitution",
        "label": "Constitution and public institutions",
        "keywords": ["constitution", "constitutional", "ustav", "public institutions"],
    },
    {
        "key": "defamation_media",
        "label": "Defamation, insult, and media response",
        "keywords": ["defamation", "insult", "media", "civil liability"],
    },
    {
        "key": "elections_campaigns",
        "label": "Elections and campaign conduct",
        "keywords": ["election", "campaign", "electoral"],
    },
    {
        "key": "criminal_procedure",
        "label": "Criminal allegations and procedure",
        "keywords": ["criminal", "crime", "procedure", "presumption"],
    },
    {
        "key": "anti_corruption",
        "label": "Anti-corruption and conflict of interest",
        "keywords": ["corruption", "conflict of interest", "public office"],
    },
    {
        "key": "public_information",
        "label": "Free access to public information",
        "keywords": ["public information", "access to information", "transparency"],
    },
    {
        "key": "legal_aid",
        "label": "Legal aid and access to justice",
        "keywords": ["legal aid", "access to justice", "legal support"],
    },
]


# ── Database setup ────────────────────────────────────────────────────

engine = None
SessionFactory = None


def _db_connection_ceiling() -> int:
    return max(settings.db_pool_size + settings.db_max_overflow, 1)


def _prepare_schema(engine) -> None:
    """Create the schema on an empty database; never alter a used one.

    `create_all` creates tables that are absent and cannot add a column
    to a table that exists, and it writes nothing to `alembic_version`.
    Called on every start, as it was, it quietly produced a database
    nobody designed: each later migration's new *tables* present because
    a start-up made them, each later migration's new *columns* missing
    because `create_all` cannot add one, and the version still naming an
    old revision -- so `alembic upgrade head` died on the first table
    that already existed and the database could not be moved forward at
    all.

    The owner's own database reached that state by 29 November 2026:
    stamped eight revisions back, and missing the audit log, the brief
    subscriber list, the TOTP columns and the identity-verification
    columns that four shipped features read.

    So: an empty database is created and stamped, which is what a first
    run needs. A database with tables in it is left exactly as it is,
    and anything missing is reported rather than half-made.
    """
    inspector = sqlalchemy_inspect(engine)
    existing = set(inspector.get_table_names())
    if not existing - {"alembic_version"}:
        create_all_tables(engine)
        try:
            config = AlembicConfig(str(settings.base_dir / "alembic.ini"))
            config.set_main_option(
                "script_location", str(settings.base_dir / "migrations")
            )
            head = AlembicScriptDirectory.from_config(config).get_current_head()
            with engine.begin() as connection:
                connection.execute(text(
                    "CREATE TABLE IF NOT EXISTS alembic_version "
                    "(version_num VARCHAR(32) NOT NULL PRIMARY KEY)"
                ))
                connection.execute(text("DELETE FROM alembic_version"))
                connection.execute(
                    text("INSERT INTO alembic_version (version_num) VALUES (:rev)"),
                    {"rev": head},
                )
            logger.info("schema_created", stamped=head)
        except Exception as error:  # a stamp failure must not stop a dev run
            logger.warning("schema_stamp_failed", error=str(error))
        return

    try:
        missing, by_hand = inspect_drift(engine)
    except Exception as error:
        logger.warning("schema_check_failed", error=str(error))
        return
    if missing or by_hand:
        logger.error(
            "schema_behind_models",
            addable=len(missing),
            needs_a_person=len(by_hand),
            first=[described for _, described, _ in (missing + by_hand)][:5],
            fix=operator_command("repair_schema.py", "--apply"),
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database on startup."""
    global engine, SessionFactory
    engine = get_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout_seconds,
    )
    _prepare_schema(engine)
    SessionFactory = get_session_factory(engine)

    # Every route handler here is a sync def, so FastAPI runs it on anyio's
    # worker threads. Allowing more of those than the pool can serve only
    # moves the queue to pool_timeout, where waiting ends in a 500 instead.
    limiter = anyio.to_thread.current_default_thread_limiter()
    limiter.total_tokens = _db_connection_ceiling()

    logger.info(
        "database_initialized",
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        worker_threads=limiter.total_tokens,
    )
    yield
    engine.dispose()


# Any localhost port, which Vite needs while its port moves around.
_DEV_ORIGIN_REGEX = r"^https?://(localhost|127\.0\.0\.1):\d+$"


def _cors_origin_regex() -> Optional[str]:
    """Allow loopback origins in development only.

    In production CORS_ORIGINS names the real origins; matching every
    localhost port there just adds trusted origins nobody asked for.
    """
    return None if _IS_PRODUCTION else _DEV_ORIGIN_REGEX


def _cors_origins() -> list[str]:
    origins = [
        origin.strip()
        for origin in str(settings.cors_origins or "").split(",")
        if origin.strip()
    ]
    return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]


_IS_PRODUCTION = str(settings.app_env).lower() in {"production", "prod"}


def operator_command(script: str, *args: str) -> str:
    """A command line the operator can actually paste on this host.

    Four panels used to hard-code a Windows interpreter path and
    backslash script paths. On a POSIX deployment -- which is what these
    panels were being read on -- every one of them was a command that
    could only fail, printed next to the problem it was supposed to fix.
    """
    if sys.platform.startswith("win"):
        interpreter = ".\\venv\\Scripts\\python.exe"
        path = f"scripts\\{script}"
    else:
        interpreter = sys.executable
        path = f"scripts/{script}"
    return " ".join([interpreter, path, *args])

app = FastAPI(
    title="NewsIntel API",
    description="Country-level news intelligence platform",
    version="1.0.0",
    lifespan=lifespan,
    # The schema and docs UIs cannot take an auth dependency, so they would
    # publish the full API surface anonymously. Serve them outside production.
    openapi_url=None if _IS_PRODUCTION else "/openapi.json",
    docs_url=None if _IS_PRODUCTION else "/docs",
    redoc_url=None if _IS_PRODUCTION else "/redoc",
)

# Registered before CORS so it wraps the whole request, including
# responses CORS short-circuits.
app.add_middleware(AccessLogMiddleware)
# Added after, so it runs inside the access log: it needs the route the
# router matched, which only exists once the request has been through it.
app.add_middleware(ClientAccessAuditMiddleware)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Return the request id so a report can be traced to its log line.

    Starlette's default 500 is a bare "Internal Server Error" with no
    headers of ours, which is safe but untraceable: the log line had a
    request id and the person reporting the failure had nothing to
    quote. The body stays generic -- the exception text can carry a
    query, a row or a connection string -- and the detail goes to the
    log under the same id.
    """
    request_id = getattr(request.state, "request_id", None) or "unknown"
    # Resolved here rather than at import: a logger bound at module load
    # keeps whatever configuration existed then and ignores any later
    # call to configure_logging.
    structlog.get_logger("error").exception(
        "unhandled_exception",
        request_id=request_id,
        route=request.scope.get("route").path if request.scope.get("route") else request.url.path,
        method=request.method,
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error.",
            "request_id": request_id,
        },
        headers={"x-request-id": request_id},
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_origin_regex=_cors_origin_regex(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)



@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=(), payment=()"
    )
    response.headers["Cache-Control"] = (
        "no-store"
        if request.url.path.startswith("/api/v1/auth/")
        else "private, no-cache"
    )
    if _IS_PRODUCTION and request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )
    return response


def get_db() -> Session:
    """Database session dependency."""
    session = SessionFactory()
    try:
        yield session
    finally:
        session.close()


#: The only routes a session without its second factor may reach.
#: Everything else is refused, which is what makes the requirement a
#: requirement rather than a suggestion -- but locking somebody out of
#: the page where they enrol would make it unenforceable instead.
SECOND_FACTOR_SETUP_PATHS = frozenset({
    "/api/v1/auth/2fa/setup",
    "/api/v1/auth/2fa/confirm",
    "/api/v1/auth/logout",
})


def requires_second_factor(user: User) -> bool:
    """Whether this account must carry a second factor.

    Staff, because they can read every client. And clients on the
    plans sold to people who are under attack: this product holds, for
    a political figure, a list of everybody attacking them and drafts
    of what they intend to say (docs/PRODUCT_DIRECTION.md gap C).
    """
    if user.role in (UserRole.ADMIN, UserRole.ANALYST):
        return bool(settings.require_second_factor_for_staff)
    plans = {
        value.strip().casefold()
        for value in (settings.require_second_factor_for_plans or "").split(",")
        if value.strip()
    }
    plan = getattr(getattr(user, "client", None), "plan", None)
    return bool(plan and getattr(plan, "value", str(plan)).casefold() in plans)


def session_lifetime(user: User) -> datetime.timedelta:
    """How long a session lasts. Shorter for the accounts worth stealing."""
    hours = (
        settings.privileged_token_expiry_hours
        if requires_second_factor(user)
        else settings.token_expiry_hours
    )
    return datetime.timedelta(hours=max(1, hours))


def get_current_user(
    http_request: Request,
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    """Resolve bearer token to an active user, and to a proved session."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    token_hash = _hash_token(token)
    auth = (
        db.query(AuthToken)
        .filter(
            AuthToken.token_hash == token_hash,
            AuthToken.revoked_at.is_(None),
            AuthToken.expires_at > utc_now(),
        )
        .first()
    )
    if not auth or not auth.user or not auth.user.is_active:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    user = auth.user
    if (
        requires_second_factor(user)
        and not auth.second_factor_verified
        and http_request.url.path not in SECOND_FACTOR_SETUP_PATHS
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "This account needs a second factor. Enrol one at "
                "/api/v1/auth/2fa/setup; this session can reach nothing else "
                "until it has."
            ),
        )

    # Read by the audit middleware after the response, which is the one
    # place that sees both the authenticated user and the route it was
    # for. See ClientDataAccess.
    http_request.state.actor_user_id = user.id
    http_request.state.actor_role = user.role.value
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin role required")
    return user


def require_staff(user: User = Depends(get_current_user)) -> User:
    if user.role not in (UserRole.ADMIN, UserRole.ANALYST):
        raise HTTPException(status_code=403, detail="Staff role required")
    return user


# ── Helper: Convert ORM → Pydantic ───────────────────────────────────

def article_to_response(article: Article) -> ArticleResponse:
    """Convert Article ORM model to API response."""
    return ArticleResponse(
        id=article.id,
        title=article.title,
        url=article.url,
        content=article.content,
        source_name=article.source.name if article.source else "Unknown",
        author=article.author,
        language=article.language,
        published_at=article.published_at,
        fetched_at=article.fetched_at,
        ingested_at=article.ingested_at,
        ingestion_method=article.ingestion_method,
        platform=article.platform,
        external_id=article.external_id,
        platform_account_id=article.platform_account_id,
        platform_account_name=article.platform_account_name,
        word_count=article.word_count,
        quality_status=article.quality_status or "active",
        quality_notes=article.quality_notes,
        quality_reviewed_at=article.quality_reviewed_at,
        image_url=article.image_url,
        summaries=[
            ArticleSummary(
                text=s.text,
                summary_type=s.summary_type.value,
                language=s.language,
            )
            for s in article.summaries
        ],
        categories=[
            ArticleCategory(
                category=c.category,
                confidence=c.confidence,
                is_primary=c.is_primary,
            )
            for c in article.categories
        ],
        entities=[
            ArticleEntity(
                entity_id=m.entity_id,
                name=m.entity.name,
                entity_type=corrected_entity_type(m.entity.name, m.entity.entity_type.value),
                mention_count=m.mention_count,
                context=m.context_snippet,
            )
            for m in article.entity_mentions
            if is_client_publishable_entity(m.entity)
            and is_likely_entity_name(m.entity.name, m.entity.entity_type.value)
        ],
    )


def _active_article_query(query):
    return query.filter(active_article_filter())


def _entity_to_response(entity: Entity) -> EntityResponse:
    metadata = entity.metadata_json or {}
    provenance = metadata.get("provenance", [])
    if isinstance(provenance, str):
        provenance = [provenance]
    matched_aliases = metadata.get("matched_aliases", metadata.get("aliases", []))
    if isinstance(matched_aliases, str):
        matched_aliases = [matched_aliases]
    return EntityResponse(
        id=entity.id,
        name=entity.name,
        canonical_name=entity.canonical_name,
        entity_type=corrected_entity_type(entity.name, entity.entity_type.value),
        status=entity.status.value if entity.status else "auto",
        review_notes=entity.review_notes,
        provenance=provenance,
        confidence=metadata.get("confidence"),
        publishable=is_client_publishable_entity(entity),
        matched_aliases=matched_aliases,
        decision_reasons=metadata.get("decision_reasons", []),
        evidence_count=int(metadata.get("evidence_count") or 0),
        trust_tier=str(metadata.get("trust_tier") or "legacy"),
        total_mentions=entity.total_mentions,
        first_seen_at=entity.first_seen_at,
        last_seen_at=entity.last_seen_at,
    )


def _recompute_entity_totals(db: Session, entity: Entity):
    total = (
        db.query(func.coalesce(func.sum(EntityMention.mention_count), 0))
        .filter(EntityMention.entity_id == entity.id)
        .scalar()
    )
    last_seen = (
        db.query(func.max(Article.published_at))
        .join(EntityMention, EntityMention.article_id == Article.id)
        .filter(EntityMention.entity_id == entity.id)
        .scalar()
    )
    entity.total_mentions = int(total or 0)
    if last_seen:
        entity.last_seen_at = last_seen


def _merge_entity_records(db: Session, source: Entity, target: Entity):
    """Move mentions from source to target and hide the duplicate source."""
    source_mentions = (
        db.query(EntityMention)
        .filter(EntityMention.entity_id == source.id)
        .all()
    )
    for mention in source_mentions:
        existing = (
            db.query(EntityMention)
            .filter(
                EntityMention.entity_id == target.id,
                EntityMention.article_id == mention.article_id,
            )
            .first()
        )
        if existing:
            existing.mention_count += mention.mention_count
            if not existing.context_snippet:
                existing.context_snippet = mention.context_snippet
            db.delete(mention)
        else:
            mention.entity_id = target.id

    _repoint_entity_references(db, source, target)

    source.status = EntityStatus.HIDDEN
    source.review_notes = f"Merged into entity #{target.id}: {target.name}"
    source.reviewed_at = utc_now()
    target.status = EntityStatus.APPROVED
    _recompute_entity_totals(db, target)
    _recompute_entity_totals(db, source)


def _repoint_entity_references(db: Session, source: Entity, target: Entity) -> dict:
    """Everything else that points at the row about to be hidden.

    Five tables carry an `entities.id`, and the merge moved exactly one
    of them. A watchlist item, an office record or a saved briefing left
    pointing at the hidden duplicate goes on referring to a row the
    product no longer shows -- so a client watching a name through a
    resolved id would, after the merge that was supposed to improve
    their coverage, match nothing at all.
    """
    moved = {"watchlist_items": 0, "entity_roles": 0, "saved_briefings": 0}

    for item in (
        db.query(ClientWatchlistItem)
        .filter(ClientWatchlistItem.entity_id == source.id).all()
    ):
        item.entity_id = target.id
        moved["watchlist_items"] += 1
        _invalidate_client_dashboard_cache(db, item.client_id)

    for briefing in (
        db.query(SavedBriefing)
        .filter(SavedBriefing.entity_id == source.id).all()
    ):
        briefing.entity_id = target.id
        moved["saved_briefings"] += 1

    # Roles move whole. `uq_entity_role_source_ref` is unique on
    # (source_kind, source_ref) across the table rather than per
    # entity, so the same statement cannot already be recorded against
    # both spellings of a name and repointing cannot collide. A first
    # draft here carried a branch that dropped such a duplicate; the
    # constraint makes that state unreachable, and a guard against a
    # state the database forbids is not a guard.
    for role in db.query(EntityRole).filter(EntityRole.entity_id == source.id).all():
        role.entity_id = target.id
        moved["entity_roles"] += 1
    db.query(EntityRole).filter(
        EntityRole.institution_entity_id == source.id
    ).update({"institution_entity_id": target.id}, synchronize_session=False)
    return moved


def _story_cluster_to_response(cluster: StoryCluster) -> dict:
    articles = sorted(
        cluster.articles,
        key=lambda link: (
            link.article.published_at
            or link.article.fetched_at
            or link.article.ingested_at
            or datetime.datetime.min
        ),
        reverse=True,
    )
    source_stats: dict[int, dict] = {}
    for link in articles:
        if not link.article or not link.source:
            continue
        stat = source_stats.setdefault(
            link.source.id,
            {
                "source_id": link.source.id,
                "source_name": link.source.name,
                "source_type": link.source.source_type,
                "political_leaning": link.source.political_leaning,
                "reliability_score": link.source.reliability_score,
                "article_count": 0,
                "first_published_at": None,
                "latest_published_at": None,
            },
        )
        stat["article_count"] += 1
        article_date = link.article.published_at or link.article.fetched_at or link.article.ingested_at
        if article_date and (
            not stat["latest_published_at"] or article_date > stat["latest_published_at"]
        ):
            stat["latest_published_at"] = article_date
        # When this source first carried the story, which is what says
        # whether it followed the originator or published alongside it.
        # Its latest article cannot answer that: an outlet that keeps
        # updating a story it broke would look like a late, independent
        # confirmation of itself.
        if article_date and (
            not stat["first_published_at"] or article_date < stat["first_published_at"]
        ):
            stat["first_published_at"] = article_date
    aggregator_stats = [
        row for row in source_stats.values()
        if row["source_type"] == "aggregator"
    ]
    evidence_stats = [
        row for row in source_stats.values()
        if row["source_type"] != "aggregator"
    ]
    original_source_count = len(evidence_stats)
    aggregator_source_count = len(aggregator_stats)
    spread_hours = None
    if cluster.first_published_at and cluster.last_published_at:
        spread_hours = round(
            (cluster.last_published_at - cluster.first_published_at).total_seconds() / 3600,
            1,
        )
    validation_explanation = (
        f"Validated by {original_source_count} original sources, including "
        f"{cluster.high_reliability_source_count} high-reliability sources."
        if cluster.status == "validated"
        else f"Reported by {original_source_count} original sources. Treat as multi-source but keep checking attribution."
        if cluster.status == "multi_source"
        else "Only one source is currently reporting this. Verify before treating it as established."
    )
    risk_flags = []
    if cluster.status == "single_source":
        risk_flags.append("single_source")
    if cluster.average_reliability and cluster.average_reliability < 0.55:
        risk_flags.append("low_average_reliability")
    if original_source_count >= 4:
        risk_flags.append("fast_spreading")
    if aggregator_source_count:
        risk_flags.append("aggregator_indexed")
        validation_explanation += f" Also indexed by {aggregator_source_count} aggregator source(s), which signals spread but is not counted as independent evidence."
    return {
        "id": cluster.id,
        "title": cluster.title,
        "status": cluster.status,
        "validation_explanation": validation_explanation,
        "country_code": cluster.country_code,
        "article_count": cluster.article_count,
        "source_count": cluster.source_count,
        "original_source_count": original_source_count,
        "aggregator_source_count": aggregator_source_count,
        "aggregator_sources": [row["source_name"] for row in aggregator_stats],
        "high_reliability_source_count": cluster.high_reliability_source_count,
        "average_reliability": round(cluster.average_reliability or 0, 2),
        "spread_hours": spread_hours,
        "risk_flags": risk_flags,
        "first_published_at": cluster.first_published_at,
        "last_published_at": cluster.last_published_at,
        "summary": cluster.summary,
        "source_breakdown": sorted(
            source_stats.values(),
            key=lambda row: (row["article_count"], row["reliability_score"] or 0),
            reverse=True,
        ),
        "sources": sorted({
            link.source.name
            for link in articles
            if link.source
        }),
        "articles": [
            {
                "article_id": link.article.id,
                "title": link.article.title,
                "url": link.article.url,
                "source_name": link.source.name if link.source else "Unknown",
                "source_reliability": link.source.reliability_score if link.source else None,
                "published_at": link.article.published_at,
                "similarity_score": round(link.similarity_score or 0, 2),
            }
            for link in articles[:8]
            if link.article
        ],
    }


def _brief_headline(risk_level: str, clusters: list[StoryCluster], trends: list[dict]) -> str:
    if clusters:
        top = clusters[0]
        if top.status == "validated":
            return f"Validated story leads the brief: {top.title}"
        return f"Top developing story: {top.title}"
    if trends:
        return f"{trends[0]['name']} is the strongest entity signal today"
    if risk_level in {"critical", "high"}:
        return f"Political risk is {risk_level}; monitor validated sources closely"
    return "Coverage is stable with no dominant validated story yet"


def _brief_recommended_actions(risk, clusters: list[StoryCluster]) -> list[str]:
    actions = []
    if risk.level in {"critical", "high"}:
        actions.append("Review high-risk articles and prepare sourced talking points before public response.")
    if any(cluster.status == "single_source" for cluster in clusters):
        actions.append("Verify single-source stories independently before using them in briefings.")
    if any(cluster.status == "validated" for cluster in clusters):
        actions.append("Prioritize validated cross-source stories in the morning briefing.")
    if risk.metrics.get("attack_hits"):
        actions.append("Check whether attack-language themes affect any client watchlists.")
    actions.append("Refresh ingestion and story clustering before sending a client-facing digest.")
    return actions[:5]


def client_to_response(client: Client) -> ClientResponse:
    """Convert Client ORM model to API response."""
    return ClientResponse(
        id=client.id,
        name=client.name,
        email=client.email,
        client_type=client.client_type.value,
        plan=client.plan.value,
        country_code=client.country_code,
        language=client.language,
        risk_tolerance=client.risk_tolerance,
        is_active=client.is_active,
        settings=client.settings_json or {},
        identity_verified=client.identity_verified_at is not None,
        identity_verified_at=client.identity_verified_at,
        created_at=client.created_at,
    )


def _resolve_watchlist_item(
    db: Session, client: Client, item: ClientWatchlistItem,
) -> watchlist_resolution.Resolution:
    """Attach the registry entity this name means, where there is one.

    Only for the two types that name somebody, and only when nobody has
    already chosen an id: whoever picked a row from the entity search --
    an operator, or since section E the client themselves -- knows
    better than a string match does.

    An id never replaces the text. See
    `src.search.watchlist_resolution` for the measurement that settles
    it -- resolving "Венко Филипче" to his registry row and matching on
    that alone loses ten Albanian-language articles about him.
    """
    if item.item_type not in (
        WatchlistItemType.ENTITY, WatchlistItemType.OPPONENT,
    ):
        return watchlist_resolution.Resolution(reason="not_applicable")
    if item.entity_id:
        entity = db.get(Entity, item.entity_id)
        return watchlist_resolution.Resolution(
            entity_id=item.entity_id,
            entity_name=entity.name if entity else None,
            # Not "chosen_by_operator": a client picks their own
            # names now, and the reason is read on their screen.
            reason="chosen_from_registry",
        )
    resolution = watchlist_resolution.resolve(
        db, item.value, label=item.label, country_code=client.country_code,
    )
    if resolution.resolved:
        item.entity_id = resolution.entity_id
    return resolution


def watchlist_item_to_response(item: ClientWatchlistItem) -> WatchlistItemResponse:
    """Convert watchlist ORM model to API response."""
    return WatchlistItemResponse(
        id=item.id,
        client_id=item.client_id,
        item_type=item.item_type.value,
        label=item.label,
        value=item.value,
        entity_id=item.entity_id,
        source_id=item.source_id,
        facebook_page_url=item.facebook_page_url,
        priority=item.priority,
        alert_enabled=item.alert_enabled,
        response_assist_enabled=item.response_assist_enabled,
        notes=item.notes,
        created_at=item.created_at,
    )


def facebook_monitor_to_response(
    monitor: FacebookPageMonitor,
) -> FacebookPageMonitorResponse:
    """Convert Facebook monitor ORM model to API response."""
    return FacebookPageMonitorResponse(
        id=monitor.id,
        name=monitor.name,
        url=monitor.url,
        page_handle=monitor.page_handle,
        page_id=monitor.page_id,
        country_code=monitor.country_code,
        language=monitor.language,
        monitor_type=monitor.monitor_type,
        source_type=monitor.source_type,
        political_leaning=monitor.political_leaning,
        ownership=monitor.ownership,
        reliability_score=monitor.reliability_score,
        is_active=monitor.is_active,
        last_fetched_at=monitor.last_fetched_at,
        notes=monitor.notes,
        created_at=monitor.created_at,
    )


def incident_to_response(incident: ClientIncident) -> IncidentResponse:
    """Convert incident ORM model to API response."""
    return IncidentResponse(
        id=incident.id,
        client_id=incident.client_id,
        watchlist_item_id=incident.watchlist_item_id,
        title=incident.title,
        severity=incident.severity,
        status=incident.status.value,
        summary=incident.summary,
        recommended_posture=incident.recommended_posture,
        legal_review_flags=incident.legal_review_flags or [],
        evidence_steps=incident.evidence_steps or [],
        draft_responses=incident.draft_responses or [],
        source_article_ids=incident.source_article_ids or [],
        first_seen_at=incident.first_seen_at,
        last_seen_at=incident.last_seen_at,
        created_at=incident.created_at,
    )


def evidence_to_response(evidence: ClientIncidentEvidence) -> EvidenceResponse:
    """Convert evidence ORM model to API response."""
    return EvidenceResponse(
        id=evidence.id,
        incident_id=evidence.incident_id,
        article_id=evidence.article_id,
        url=evidence.url,
        title=evidence.title,
        source_name=evidence.source_name,
        evidence_type=evidence.evidence_type,
        captured_at=evidence.captured_at,
        published_at=evidence.published_at,
        content_hash=evidence.content_hash,
        screenshot_path=evidence.screenshot_path,
        notes=evidence.notes,
    )


def _model_to_export_dict(model) -> dict:
    """Serialize Pydantic response models for PDF export payloads."""
    if hasattr(model, "model_dump"):
        return model.model_dump(mode="json")
    if hasattr(model, "dict"):
        return model.dict()
    return dict(model)


def _report_list_item(report: Report) -> ReportListItem:
    return ReportListItem(
        id=report.id,
        title=report.title,
        country_code=report.country_code,
        format=report.format.value if hasattr(report.format, "value") else str(report.format),
        categories_filter=report.categories_filter,
        date_from=report.date_from,
        date_to=report.date_to,
        file_path=report.file_path,
        article_count=report.article_count,
        created_at=report.created_at,
        download_url=f"/api/v1/reports/{report.id}/download",
    )


def saved_briefing_to_response(briefing: SavedBriefing) -> SavedBriefingResponse:
    return SavedBriefingResponse(
        id=briefing.id,
        client_id=briefing.client_id,
        briefing_type=briefing.briefing_type,
        title=briefing.title,
        country_code=briefing.country_code,
        topic=briefing.topic,
        entity_id=briefing.entity_id,
        watchlist_item_id=briefing.watchlist_item_id,
        report_id=briefing.report_id,
        status=briefing.status or "active",
        folder=briefing.folder,
        tags=_saved_briefing_tags(briefing.tags),
        notes=briefing.notes,
        payload=briefing.payload or {},
        source_article_ids=briefing.source_article_ids or [],
        confidence=briefing.confidence or {},
        created_at=briefing.created_at,
        updated_at=briefing.updated_at,
    )


def _saved_briefing_tags(value) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return []


def legal_document_to_response(document: LegalDocument) -> LegalDocumentResponse:
    """Convert legal document ORM model to API response."""
    return LegalDocumentResponse(
        id=document.id,
        title=document.title,
        country_code=document.country_code,
        legal_area=document.legal_area,
        source_url=document.source_url,
        source_name=document.source_name,
        source_status=document.source_status.value,
        language=document.language,
        tags=document.tags or [],
        summary=document.summary,
        reference_text=document.reference_text,
        content_hash=document.content_hash,
        local_path=document.local_path,
        downloaded_at=document.downloaded_at,
        text_length=len(document.document_text or ""),
        article_refs=document.article_refs,
        confidence_score=document.confidence_score,
        date_accessed=document.date_accessed,
        verified_at=document.verified_at,
        notes=document.notes,
        created_at=document.created_at,
    )


def user_to_response(user: User) -> UserResponse:
    """Convert user ORM model to API response."""
    return UserResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role.value,
        client_id=user.client_id,
        is_active=user.is_active,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


SAVED_SEARCH_FILTERS = {
    "category", "source_id", "language", "date_from", "date_to", "date_basis",
    "entity_id", "source_type", "min_reliability", "sentiment", "exact_phrase",
}


def _clean_saved_search_filters(filters: dict) -> dict:
    """Keep only article-search filters and JSON-safe scalar values."""
    cleaned: dict = {}
    for key, value in (filters or {}).items():
        if key not in SAVED_SEARCH_FILTERS or value in (None, ""):
            continue
        if isinstance(value, (str, int, float, bool)):
            cleaned[key] = value
    return cleaned


def saved_search_to_response(item: SavedSearch) -> SavedSearchResponse:
    return SavedSearchResponse(
        id=item.id,
        title=item.title,
        query=item.query,
        filters=item.filters or {},
        is_pinned=bool(item.is_pinned),
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


# ── Routes: Articles ─────────────────────────────────────────────────

@app.get("/api/v1/articles", response_model=ArticleListResponse)
def list_articles(
    q: Optional[str] = None,
    category: Optional[str] = None,
    source_id: Optional[int] = None,
    country_code: Optional[str] = None,
    language: Optional[str] = None,
    date_from: Optional[datetime.datetime] = None,
    date_to: Optional[datetime.datetime] = None,
    date_basis: str = Query(default="published", pattern="^(published|fetched|ingested)$"),
    entity_id: Optional[int] = None,
    exact_phrase: bool = False,
    source_type: Optional[str] = None,
    min_reliability: Optional[float] = Query(default=None, ge=0, le=1),
    sentiment: Optional[str] = Query(default=None, pattern="^(positive|negative|neutral)$"),
    limit: int = Query(default=20, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """List and search articles with filters."""
    search = SearchEngine(db)
    filters = SearchFilters(
        query=q,
        category=category,
        source_id=source_id,
        country_code=country_code,
        language=language,
        date_from=date_from,
        date_to=date_to,
        date_basis=date_basis,
        entity_id=entity_id,
        exact_phrase=exact_phrase,
        source_type=source_type,
        min_reliability=min_reliability,
        sentiment=sentiment,
        limit=limit,
        offset=offset,
    )
    result = search.search_articles(filters)

    return ArticleListResponse(
        articles=[article_to_response(a) for a in result["articles"]],
        total=result["total"],
        limit=result["limit"],
        offset=result["offset"],
        has_more=result["has_more"],
    )


@app.get("/api/v1/articles/{article_id}", response_model=ArticleResponse)
def get_article(
    article_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Get a single article with full details."""
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    return article_to_response(article)


@app.get("/api/v1/saved-searches", response_model=list[SavedSearchResponse])
def list_saved_searches(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List only the current user's reusable searches."""
    items = (
        db.query(SavedSearch)
        .filter(SavedSearch.user_id == user.id)
        .order_by(desc(SavedSearch.is_pinned), desc(SavedSearch.updated_at))
        .limit(50)
        .all()
    )
    return [saved_search_to_response(item) for item in items]


@app.post("/api/v1/saved-searches", response_model=SavedSearchResponse)
def create_saved_search(
    request: SavedSearchCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Save the current search without exposing it to another account."""
    item = SavedSearch(
        user_id=user.id,
        client_id=user.client_id,
        title=request.title.strip(),
        query=(request.query or "").strip() or None,
        filters=_clean_saved_search_filters(request.filters),
        is_pinned=request.is_pinned,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return saved_search_to_response(item)


@app.patch("/api/v1/saved-searches/{search_id}", response_model=SavedSearchResponse)
def update_saved_search(
    search_id: int,
    request: SavedSearchUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = db.query(SavedSearch).filter(
        SavedSearch.id == search_id,
        SavedSearch.user_id == user.id,
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Saved search not found")
    values = request.model_dump(exclude_unset=True)
    if "title" in values:
        item.title = values["title"].strip()
    if "query" in values:
        item.query = (values["query"] or "").strip() or None
    if "filters" in values:
        item.filters = _clean_saved_search_filters(values["filters"] or {})
    if "is_pinned" in values:
        item.is_pinned = bool(values["is_pinned"])
    db.commit()
    db.refresh(item)
    return saved_search_to_response(item)


@app.delete("/api/v1/saved-searches/{search_id}")
def delete_saved_search(
    search_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = db.query(SavedSearch).filter(
        SavedSearch.id == search_id,
        SavedSearch.user_id == user.id,
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Saved search not found")
    db.delete(item)
    db.commit()
    return {"status": "deleted", "id": search_id}


# ── Routes: Entities ─────────────────────────────────────────────────

@app.get("/api/v1/entities", response_model=list[EntityResponse])
def list_entities(
    q: Optional[str] = None,
    entity_type: Optional[str] = None,
    limit: int = Query(default=20, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Search entities by name."""
    search = SearchEngine(db)
    etype = EntityType(entity_type) if entity_type else None
    entities = search.search_entities(q or "", entity_type=etype, limit=limit)

    return [_entity_to_response(entity) for entity in entities]


@app.get("/api/v1/entities/{entity_id}/articles",
         response_model=EntityDetailResponse)
def get_entity_articles(
    entity_id: int,
    limit: int = Query(default=20, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Get all articles mentioning a specific entity."""
    search = SearchEngine(db)
    result = search.get_entity_articles(entity_id, limit=limit, offset=offset)

    if not result["entity"]:
        raise HTTPException(status_code=404, detail="Entity not found")

    entity = result["entity"]
    return EntityDetailResponse(
        entity=_entity_to_response(entity),
        articles=[
            EntityArticle(
                article_id=item["article"].id,
                title=item["article"].title,
                url=item["article"].url,
                source_name=(
                    item["article"].source.name
                    if item["article"].source else "Unknown"
                ),
                published_at=item["article"].published_at,
                mention_count=item["mention_count"],
                context=item["context"],
                sentiment=item["sentiment"],
            )
            for item in result["articles"]
        ],
        total=result["total"],
        has_more=result["has_more"],
    )


#: What makes a queued name worth a person's minute.
#:
#: Measured on a real 1,578-article corpus: 562 names in the queue, of
#: which 529 appeared in exactly one outlet and 504 in exactly one
#: article. A name seen once, in one outlet, carries almost no evidence
#: for a reviewer and will almost never matter to a client -- and five
#: hundred of them hide the thirty that do. So the queue is served by
#: tier and says how many are in each, rather than handing somebody an
#: undifferentiated wall and hoping they start.
REVIEW_TIERS = ("corroborated", "repeated", "thin")


def review_tier(source_count: int, article_count: int) -> str:
    """Which tier a candidate's evidence puts it in."""
    if source_count >= 2:
        return "corroborated"
    if article_count >= 2:
        return "repeated"
    return "thin"


def _review_evidence(db: Session, entity_ids: list[int]) -> dict[int, dict]:
    """Outlets, counts and one example sentence per queued name.

    One grouped query and one example query for the whole page rather
    than two per row: the queue is a page of a hundred and the old
    screen would have been a hundred round trips to show what it
    already had the ids for.
    """
    if not entity_ids:
        return {}
    rows = (
        db.query(
            EntityMention.entity_id,
            Source.name.label("outlet"),
            func.count(func.distinct(EntityMention.article_id)).label("articles"),
        )
        .join(Article, Article.id == EntityMention.article_id)
        .outerjoin(Source, Source.id == Article.source_id)
        .filter(EntityMention.entity_id.in_(entity_ids))
        .group_by(EntityMention.entity_id, Source.name)
        .all()
    )
    evidence: dict[int, dict] = {}
    for entity_id, outlet, articles in rows:
        record = evidence.setdefault(
            entity_id, {"outlets": [], "article_count": 0, "example": None}
        )
        if outlet and outlet not in record["outlets"]:
            record["outlets"].append(outlet)
        record["article_count"] += int(articles or 0)

    examples = (
        db.query(EntityMention.entity_id, EntityMention.context_snippet)
        .filter(
            EntityMention.entity_id.in_(entity_ids),
            EntityMention.context_snippet.isnot(None),
        )
        .all()
    )
    for entity_id, snippet in examples:
        record = evidence.setdefault(
            entity_id, {"outlets": [], "article_count": 0, "example": None}
        )
        if record["example"] is None and snippet:
            record["example"] = _tidy_snippet(snippet)
    return evidence


def _tidy_snippet(snippet: str) -> str:
    """One readable sentence out of a stored context window.

    Snippets are cut from article text and carry whatever the scraper
    left at the edge -- a comment count, a timestamp, a line break
    mid-sentence. This is the single line a reviewer reads to decide
    whether a name is real, so it should not open with "27".
    """
    lines = (snippet or "").splitlines()
    # A number alone on a line is a comment count or a timestamp the
    # scraper left at the edge. A number inside a line is part of the
    # sentence: stripping leading digits wholesale turned "2026 година
    # беше тешка" into "година беше тешка".
    while lines and not any(character.isalpha() for character in lines[0]):
        lines.pop(0)
    return " ".join(" ".join(lines).split())[:400]


@app.get("/api/v1/admin/entities/review/summary", response_model=ReviewQueue)
def entity_review_summary(
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """How big the queue is and what shape it is in, without the rows."""
    counts = _review_tier_counts(db)
    return ReviewQueue(
        candidates=[],
        tier="summary",
        note=_queue_note(counts),
        **counts,
    )


def _review_evidence_counts(db: Session):
    """(entity id, distinct outlets, distinct articles) for everything queued.

    One query, used both to count the tiers for the note and to choose
    which names a tier's page may contain. They were two different
    pieces of arithmetic before, which is how the note could promise
    names the page had no way to reach.
    """
    return (
        db.query(
            Entity.id,
            func.count(func.distinct(Article.source_id)).label("sources"),
            func.count(func.distinct(EntityMention.article_id)).label("articles"),
        )
        .outerjoin(EntityMention, EntityMention.entity_id == Entity.id)
        .outerjoin(Article, Article.id == EntityMention.article_id)
        .filter(Entity.status == EntityStatus.NEEDS_REVIEW)
        .group_by(Entity.id)
        .all()
    )


def _review_tier_counts(db: Session) -> dict[str, int]:
    rows = _review_evidence_counts(db)
    counts = {"total_queued": len(rows), "corroborated": 0, "repeated": 0, "thin": 0}
    for _, sources, articles in rows:
        counts[review_tier(int(sources or 0), int(articles or 0))] += 1
    return counts


def _queue_note(counts: dict[str, int]) -> str:
    if not counts["total_queued"]:
        return "Nothing is waiting for review."
    return (
        f"{counts['total_queued']} name(s) waiting. "
        f"{counts['corroborated']} carried by more than one outlet, "
        f"{counts['repeated']} seen more than once in a single outlet, "
        f"{counts['thin']} seen once. Start with the first group: a name "
        "seen once in one outlet is rarely decidable and rarely matters."
    )


@app.post("/api/v1/admin/entities/review/bulk", response_model=EntityBulkReviewResult)
def bulk_review_entities(
    request: EntityBulkReview,
    db: Session = Depends(get_db),
    reviewer: User = Depends(require_staff),
):
    """One decision, many names.

    Approving thirty names was thirty requests, which is a large part
    of why the queue stood at 562. Every row still gets its own
    reviewed_at and its own audit note; only the round trip is shared.
    """
    try:
        status = EntityStatus(request.status)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Unknown status {request.status!r}")
    if status not in (EntityStatus.APPROVED, EntityStatus.HIDDEN):
        raise HTTPException(
            status_code=400,
            detail="Bulk review may only approve or hide. Renaming and "
                   "retyping are per-entity decisions.",
        )
    wanted = list(dict.fromkeys(request.entity_ids))[:500]
    if not wanted:
        return EntityBulkReviewResult(updated=0, skipped=[], status=status.value)

    found = {
        entity.id: entity
        for entity in db.query(Entity).filter(Entity.id.in_(wanted)).all()
    }
    updated = 0
    skipped = []
    for entity_id in wanted:
        entity = found.get(entity_id)
        if entity is None:
            skipped.append(entity_id)
            continue
        entity.status = status
        entity.reviewed_at = utc_now()
        metadata = dict(entity.metadata_json or {})
        metadata["reviewed_by"] = reviewer.email
        metadata["reviewed_in_bulk"] = True
        entity.metadata_json = metadata
        updated += 1
    db.commit()
    logger.info(
        "entities_bulk_reviewed",
        status=status.value, updated=updated, skipped=len(skipped),
        reviewer=reviewer.email,
    )
    return EntityBulkReviewResult(updated=updated, skipped=skipped, status=status.value)


@app.get("/api/v1/admin/entities/review", response_model=ReviewQueue)
def list_entities_for_review(
    status: Optional[str] = Query(default=None),
    tier: str = Query(default="corroborated"),
    limit: int = Query(default=100, le=300),
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Names waiting on a decision, with the evidence to make it.

    Served by evidence tier, not as one list. See REVIEW_TIERS: the
    queue is mostly names seen once in one outlet, and serving those
    beside the ones several outlets carry is how a queue of five
    hundred stays a queue of five hundred.

    `tier=all` returns the old behaviour for anyone who wants it.
    """
    if tier not in REVIEW_TIERS and tier != "all":
        raise HTTPException(
            status_code=400,
            detail=f"Unknown tier {tier!r}. One of: {', '.join(REVIEW_TIERS)}, all.",
        )
    query = db.query(Entity)
    if status:
        query = query.filter(Entity.status == EntityStatus(status))
    else:
        query = query.filter(Entity.status.notin_([EntityStatus.APPROVED, EntityStatus.HIDDEN]))

    # The tier is chosen in the query, not by filtering a window after
    # it. It used to take the 800 names with the most mentions, then
    # keep whichever of those fell in the asked-for tier -- so a name
    # with two outlets behind it and few mentions was never considered,
    # and no amount of reviewing brought it closer. Measured on a
    # processed corpus: an operator who worked the queue until it
    # served nothing reached 992 of 1,271 corroborated names and 64 of
    # 147 repeated ones. The other 362 stayed in the count on the
    # screen with no page that could show them.
    if tier != "all":
        wanted_ids = [
            entity_id for entity_id, sources, articles in _review_evidence_counts(db)
            if review_tier(int(sources or 0), int(articles or 0)) == tier
        ]
        query = query.filter(Entity.id.in_(wanted_ids)) if wanted_ids else query.filter(False)

    candidates = (
        query.order_by(desc(Entity.total_mentions), Entity.name.asc())
        .limit(max(limit * 8, 400))
        .all()
    )
    shortlist = []
    for entity in candidates:
        likely = is_likely_entity_name(entity.name, entity.entity_type.value)
        if status or entity.status == EntityStatus.NEEDS_REVIEW or not likely:
            shortlist.append(entity)

    evidence = _review_evidence(db, [entity.id for entity in shortlist])
    rows: list[ReviewCandidate] = []
    for entity in shortlist:
        record = evidence.get(entity.id) or {}
        outlets = record.get("outlets") or []
        article_count = int(record.get("article_count") or 0)
        entity_tier = review_tier(len(outlets), article_count)
        if tier != "all" and entity_tier != tier:
            continue
        base = _entity_to_response(entity)
        rows.append(ReviewCandidate(
            **base.model_dump(),
            article_count=article_count,
            source_count=len(outlets),
            outlets=outlets[:6],
            example=record.get("example"),
            evidence_tier=entity_tier,
        ))
        if len(rows) >= limit:
            break

    counts = _review_tier_counts(db)
    return ReviewQueue(
        candidates=rows, tier=tier, note=_queue_note(counts), **counts,
    )


@app.patch("/api/v1/admin/entities/{entity_id}", response_model=EntityResponse)
def update_entity_review(
    entity_id: int,
    request: EntityReviewUpdate,
    db: Session = Depends(get_db),
    reviewer: User = Depends(require_staff),
):
    """Approve, hide, rename, or correct the type of an entity."""
    entity = db.get(Entity, entity_id)
    if not entity:
        raise HTTPException(status_code=404, detail="Entity not found")

    before = {
        "name": entity.name,
        "canonical_name": entity.canonical_name,
        "entity_type": entity.entity_type.value,
        "status": entity.status.value,
        "review_notes": entity.review_notes,
    }
    desired_name = (
        request.name.strip()
        if request.name is not None and request.name.strip()
        else entity.name
    )
    desired_canonical = EntityExtractor._canonicalize(desired_name)
    desired_type = (
        EntityType(request.entity_type)
        if request.entity_type is not None
        else entity.entity_type
    )
    conflict = (
        db.query(Entity)
        .filter(
            Entity.id != entity.id,
            Entity.canonical_name == desired_canonical,
            Entity.entity_type == desired_type,
        )
        .first()
    )
    if conflict:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Entity conflicts with #{conflict.id} {conflict.name!r}; "
                "merge the records instead of creating a duplicate identity."
            ),
        )
    entity.name = desired_name
    entity.canonical_name = desired_canonical
    entity.entity_type = desired_type
    if request.status is not None:
        entity.status = EntityStatus(request.status)
        entity.reviewed_at = utc_now()
    if request.review_notes is not None:
        entity.review_notes = request.review_notes

    metadata = dict(entity.metadata_json or {})
    metadata["publishable"] = entity.status == EntityStatus.APPROVED
    metadata["trust_tier"] = (
        "human_reviewed" if entity.status == EntityStatus.APPROVED
        else "rejected" if entity.status == EntityStatus.HIDDEN
        else "candidate_requires_review"
    )
    metadata["reviewed_by_user_id"] = reviewer.id
    metadata["reviewed_by_email"] = reviewer.email
    metadata["reviewed_at"] = (
        entity.reviewed_at.isoformat() if entity.reviewed_at else None
    )
    history = metadata.get("review_history") or []
    if not isinstance(history, list):
        history = []
    history.append({
        "reviewed_at": metadata["reviewed_at"] or utc_now().isoformat(),
        "reviewer_user_id": reviewer.id,
        "reviewer_email": reviewer.email,
        "before": before,
        "after": {
            "name": entity.name,
            "canonical_name": entity.canonical_name,
            "entity_type": entity.entity_type.value,
            "status": entity.status.value,
            "review_notes": entity.review_notes,
        },
    })
    metadata["review_history"] = history[-100:]
    entity.metadata_json = metadata
    entity.search_text = search_blob(
        entity.name,
        entity.canonical_name,
        *(metadata.get("aliases") or []),
    )

    db.commit()
    db.refresh(entity)
    return _entity_to_response(entity)


@app.post("/api/v1/admin/entities/bulk-hide-noise")
def bulk_hide_noise_entities(
    limit: int = Query(default=300, le=1000),
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Hide auto-created entities that fail the current quality validator."""
    candidates = (
        db.query(Entity)
        .filter(Entity.status.notin_([EntityStatus.APPROVED, EntityStatus.HIDDEN]))
        .order_by(desc(Entity.total_mentions), Entity.name.asc())
        .limit(limit)
        .all()
    )
    hidden = []
    now = utc_now()
    for entity in candidates:
        reasons = EntityExtractor.entity_quality_reasons(entity.name, entity.entity_type.value)
        if not reasons:
            continue
        entity.status = EntityStatus.HIDDEN
        entity.review_notes = f"Auto-hidden by bulk quality cleanup: {', '.join(reasons)}"
        entity.reviewed_at = now
        hidden.append(entity)
    db.commit()
    return {
        "checked": len(candidates),
        "hidden": len(hidden),
        "examples": [
            {
                "id": entity.id,
                "name": entity.name,
                "entity_type": entity.entity_type.value,
                "total_mentions": entity.total_mentions,
                "reasons": EntityExtractor.entity_quality_reasons(entity.name, entity.entity_type.value),
            }
            for entity in hidden[:20]
        ],
    }


@app.get("/api/v1/admin/entities/quality-report")
def entity_quality_report(
    limit: int = Query(default=500, le=2000),
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Summarize likely noisy entities before cleanup."""
    candidates = (
        db.query(Entity)
        .filter(Entity.status.notin_([EntityStatus.APPROVED, EntityStatus.HIDDEN]))
        .order_by(desc(Entity.total_mentions), Entity.name.asc())
        .limit(limit)
        .all()
    )
    reason_counts: dict[str, int] = {}
    suspicious = []
    suspicious_count = 0
    for entity in candidates:
        reasons = EntityExtractor.entity_quality_reasons(entity.name, entity.entity_type.value)
        if not reasons:
            continue
        suspicious_count += 1
        for reason in reasons:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
        if len(suspicious) < 30:
            suspicious.append({
                "id": entity.id,
                "name": entity.name,
                "entity_type": entity.entity_type.value,
                "status": entity.status.value,
                "total_mentions": entity.total_mentions,
                "reasons": reasons,
                "candidate_score": (entity.metadata_json or {}).get("confidence"),
                "decision_reasons": (entity.metadata_json or {}).get("decision_reasons", []),
                "evidence_count": int((entity.metadata_json or {}).get("evidence_count") or 0),
                "trust_tier": (entity.metadata_json or {}).get("trust_tier", "legacy"),
            })
    return {
        "checked": len(candidates),
        "suspicious_count": suspicious_count,
        "reason_counts": reason_counts,
        "examples": suspicious,
    }


# How many rows the staleness check looks at. A full recompute over the
# corpus is not worth doing on a dashboard request; a bounded sample
# answers the only question being asked, which is whether a backfill is
# owed.
SEARCH_SAMPLE_SIZE = 300


def _stale_search_rows(db: Session, country_code: str) -> dict:
    """Rows whose stored blob was built by an older normalizer.

    Missing blobs were already reported; these are worse, because they
    look indexed. The blob is built from the title plus other fields, so
    every token the current normalizer gets from the title has to appear
    in it. One that does not means the normalizer has changed since the
    row was written, and the stored text no longer matches what a search
    now produces -- which is exactly what happened to the words holding
    Ѓ and Ќ.
    """
    def stale(rows, source_text) -> tuple[int, list[str]]:
        count = 0
        examples: list[str] = []
        for row in rows:
            stored = row.search_text or ""
            if not stored:
                continue  # already counted as missing
            expected = search_blob(source_text(row)).split()
            if any(token not in stored for token in expected):
                count += 1
                if len(examples) < 5:
                    examples.append(source_text(row) or "")
        return count, examples

    articles = (
        db.query(Article)
        .join(Source)
        .filter(Source.country_code == country_code)
        .order_by(Article.id.desc())
        .limit(SEARCH_SAMPLE_SIZE)
        .all()
    )
    entities = (
        db.query(Entity)
        .filter(Entity.status != EntityStatus.HIDDEN)
        .order_by(Entity.id.desc())
        .limit(SEARCH_SAMPLE_SIZE)
        .all()
    )
    article_stale, article_examples = stale(articles, lambda row: row.title)
    entity_stale, entity_examples = stale(entities, lambda row: row.name)
    return {
        "sampled_articles": len(articles),
        "sampled_entities": len(entities),
        "stale_article_search_text": article_stale,
        "stale_entity_search_text": entity_stale,
        "stale_examples": [*article_examples, *entity_examples][:5],
    }


@app.get("/api/v1/admin/search/quality")
def search_quality_report(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Check Cyrillic/Latin search index readiness for demos and pilots."""
    article_scope = db.query(Article).outerjoin(Source)
    if country_code:
        article_scope = article_scope.filter(Source.country_code == country_code)

    entity_scope = db.query(Entity).filter(Entity.status != EntityStatus.HIDDEN)

    article_count = article_scope.count()
    entity_count = entity_scope.count()
    missing_article_search = article_scope.filter(
        or_(Article.search_text == None, Article.search_text == "")
    ).count()
    missing_entity_search = entity_scope.filter(
        or_(Entity.search_text == None, Entity.search_text == "")
    ).count()

    sample_queries = [
        ("latin_country", "makedonija"),
        ("cyrillic_country", "\u043c\u0430\u043a\u0435\u0434\u043e\u043d\u0438\u0458\u0430"),
        ("latin_capital", "skopje"),
        ("cyrillic_capital", "\u0441\u043a\u043e\u043f\u0458\u0435"),
        ("latin_party", "vmro"),
        ("cyrillic_party", "\u0432\u043c\u0440\u043e"),
        ("latin_party_dui", "dui"),
    ]
    query_checks = []
    for label, value in sample_queries:
        article_query = db.query(Article.id).join(Source).filter(
            Source.country_code == country_code,
            active_article_filter(),
        )
        article_condition = article_text_match(db, [value])
        if article_condition is not None:
            article_query = article_query.filter(article_condition)
        article_found = article_query.limit(1).first() is not None

        entity_query = db.query(Entity.id).filter(Entity.status != EntityStatus.HIDDEN)
        entity_condition = entity_text_match(db, [value])
        if entity_condition is not None:
            entity_query = entity_query.filter(entity_condition)
        entity_found = entity_query.limit(1).first() is not None
        query_checks.append({
            "label": label,
            "query": value,
            "variants": search_variants(value),
            "article_total": 1 if article_found else 0,
            "entity_total": 1 if entity_found else 0,
            "status": "pass" if article_found or entity_found else "warn",
        })

    missing_total = missing_article_search + missing_entity_search
    staleness = _stale_search_rows(db, country_code)
    stale_total = (
        staleness["stale_article_search_text"] + staleness["stale_entity_search_text"]
    )
    weak_queries = [item for item in query_checks if item["status"] != "pass"]
    status = "ready"
    if missing_total or stale_total:
        status = "needs_backfill"
    elif weak_queries:
        status = "needs_review"

    recommendations = []
    if missing_total:
        recommendations.append("Run scripts/backfill_search_text.py --force after ingestion or entity cleanup.")
    if stale_total:
        recommendations.append(
            f"{stale_total} of {staleness['sampled_articles'] + staleness['sampled_entities']} "
            "sampled rows were indexed by an older normalizer and will not match searches "
            "that now work. Run scripts/backfill_search_text.py --force."
        )
    if weak_queries:
        recommendations.append("Review weak demo queries; add aliases to the entity lexicon or ingest more source coverage.")
    if not recommendations:
        recommendations.append("Search normalization looks ready for Cyrillic and Latin demo queries.")

    return {
        "country_code": country_code,
        "status": status,
        "article_count": article_count,
        "entity_count": entity_count,
        "missing_article_search_text": missing_article_search,
        "missing_entity_search_text": missing_entity_search,
        **staleness,
        "query_checks": query_checks,
        "recommendations": recommendations,
        "backfill_command": operator_command("backfill_search_text.py", "--force"),
    }


@app.get("/api/v1/admin/entities/lexicon-coverage")
def entity_lexicon_coverage(
    country_code: str = "mk",
    limit: int = Query(default=20, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Compare curated country entity lexicon with entities discovered in the DB."""
    path = settings.countries_dir.parent / "entities" / f"{_code_to_filename(country_code)}.yaml"
    data = {}
    if path.exists():
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

    known_entities = []
    known_canonicals = set()
    for item in data.get("entities", []):
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        aliases = [
            alias_value(alias)
            for alias in item.get("aliases", [])
            if alias_value(alias)
        ]
        canonicals = {EntityExtractor._canonicalize(name)}
        canonicals.update(EntityExtractor._canonicalize(alias) for alias in aliases)
        known_canonicals.update(canonicals)
        known_entities.append({
            "name": name,
            "type": item.get("type", "unknown"),
            "aliases": aliases,
            "canonicals": sorted(canonicals),
        })

    db_entities = (
        db.query(Entity)
        .filter(Entity.status != EntityStatus.HIDDEN)
        .order_by(desc(Entity.total_mentions), Entity.name.asc())
        .limit(1000)
        .all()
    )
    db_by_canonical = {
        EntityExtractor._canonicalize(entity.name): entity
        for entity in db_entities
    }
    matched = []
    missing = []
    for item in known_entities:
        match = next(
            (db_by_canonical.get(canonical) for canonical in item["canonicals"] if db_by_canonical.get(canonical)),
            None,
        )
        if match:
            matched.append({
                "lexicon_name": item["name"],
                "db_entity_id": match.id,
                "db_name": match.name,
                "entity_type": match.entity_type.value,
                "total_mentions": match.total_mentions,
                "status": match.status.value,
            })
        else:
            missing.append({
                "name": item["name"],
                "entity_type": item["type"],
                "aliases": item["aliases"],
            })

    uncovered = []
    for entity in db_entities:
        canonical = EntityExtractor._canonicalize(entity.name)
        if canonical in known_canonicals:
            continue
        if not is_likely_entity_name(entity.name, entity.entity_type.value):
            continue
        uncovered.append({
            "entity_id": entity.id,
            "name": entity.name,
            "entity_type": corrected_entity_type(entity.name, entity.entity_type.value),
            "total_mentions": entity.total_mentions,
            "status": entity.status.value,
            "suggested_action": "Add to lexicon if this is a recurring Macedonian political/media entity; otherwise approve/hide in review.",
        })
        if len(uncovered) >= limit:
            break

    recommendations = []
    if missing:
        recommendations.append("Add aliases or ingest more data for curated entities that are not appearing in the database.")
    if uncovered:
        recommendations.append("Review high-mention uncovered entities and add important politicians, parties, institutions, journalists, and media owners to the YAML lexicon.")
    if not recommendations:
        recommendations.append("Curated lexicon coverage looks healthy for the current database sample.")

    return {
        "country_code": country_code,
        "lexicon_path": str(path),
        "known_count": len(known_entities),
        "matched_count": len(matched),
        "missing_count": len(missing),
        "uncovered_count": len(uncovered),
        "matched_examples": matched[:limit],
        "missing_examples": missing[:limit],
        "uncovered_entities": uncovered,
        "recommendations": recommendations,
    }


@app.post("/api/v1/admin/entities/{entity_id}/add-to-lexicon")
def add_entity_to_lexicon(
    entity_id: int,
    request: EntityLexiconAddRequest,
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Append an existing DB entity to the curated country entity lexicon YAML."""
    entity = db.get(Entity, entity_id)
    if not entity:
        raise HTTPException(status_code=404, detail="Entity not found")

    path = settings.countries_dir.parent / "entities" / f"{_code_to_filename(country_code)}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if path.exists():
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    data.setdefault("country_code", country_code)
    data.setdefault("entities", [])

    name = entity.name.strip()
    aliases = [alias.strip() for alias in request.aliases if alias.strip()]
    entity_type = request.entity_type or corrected_entity_type(entity.name, entity.entity_type.value)
    canonical_candidates = {EntityExtractor._canonicalize(name)}
    canonical_candidates.update(EntityExtractor._canonicalize(alias) for alias in aliases)
    for item in data.get("entities", []):
        existing = {EntityExtractor._canonicalize(str(item.get("name", "")))}
        existing.update(
            EntityExtractor._canonicalize(alias_value(alias))
            for alias in item.get("aliases", []) or []
            if alias_value(alias)
        )
        if canonical_candidates & existing:
            return {
                "status": "already_exists",
                "path": str(path),
                "entity_id": entity.id,
                "name": entity.name,
                "matched_lexicon_name": item.get("name"),
            }

    stamp = utc_now().strftime("%Y%m%d-%H%M%S")
    backup = None
    if path.exists():
        backup = _config_backup_dir() / f"{path.stem}-{stamp}.yaml"
        shutil.copy2(path, backup)

    item = {
        "name": name,
        "type": entity_type,
    }
    if aliases:
        item["aliases"] = aliases
    data["entities"].append(item)
    try:
        EntityRegistry.from_data(data)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    path.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=120),
        encoding="utf-8",
    )

    if request.approve_entity:
        entity.status = EntityStatus.APPROVED
        entity.review_notes = "Added to curated country entity lexicon."
        entity.reviewed_at = utc_now()
        metadata = dict(entity.metadata_json or {})
        provenance = metadata.get("provenance") or []
        if isinstance(provenance, str):
            provenance = [provenance]
        metadata.update({
            "aliases": aliases,
            "matched_aliases": aliases,
            "curated_country": country_code,
            "provenance": sorted({
                *provenance,
                "curated_lexicon",
            }),
            "confidence": 1.0,
            "publishable": True,
            "trust_tier": "curated",
            "decision_reasons": ["validated_registry_alias"],
        })
        entity.metadata_json = metadata
        entity.search_text = search_blob(name, entity.canonical_name, *aliases)
        db.commit()

    return {
        "status": "added",
        "path": str(path),
        "backup": str(backup) if backup else None,
        "entity_id": entity.id,
        "name": name,
        "entity_type": entity_type,
        "aliases": aliases,
    }


@app.post("/api/v1/admin/entities/{entity_id}/merge", response_model=EntityResponse)
def merge_entity(
    entity_id: int,
    request: EntityMergeRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Merge a duplicate entity into a target entity and recompute totals."""
    source = db.get(Entity, entity_id)
    target = db.get(Entity, request.target_entity_id)
    if not source or not target:
        raise HTTPException(status_code=404, detail="Entity not found")
    if source.id == target.id:
        raise HTTPException(status_code=400, detail="Cannot merge an entity into itself")

    _merge_entity_records(db, source, target)
    db.commit()
    db.refresh(target)
    return _entity_to_response(target)


# ── Routes: Trends ───────────────────────────────────────────────────

@app.post("/api/v1/admin/entities/recanonicalize")
def recanonicalize_entities(
    dry_run: bool = True,
    db: Session = Depends(get_db),
    staff: User = Depends(require_staff),
):
    """Recompute stored canonical names, and merge what then collides.

    `canonical_name` is written once, when a row is created, and every
    lookup in the product compares against the stored string: the
    curated lexicon merge, the watchlist resolver, the unique key
    `(canonical_name, entity_type)`. So a change to `canonicalize()`
    does not take effect on anything already stored -- it quietly
    divides the table into rows that were canonicalised the old way and
    rows that were canonicalised the new way, and nothing says so.

    When the canonicaliser learned to fold Albanian ç and ë, 766 of the
    corpus's 6,707 rows were left behind. `Filipçe` kept the stored form
    `filipçe` while the registry's own alias `Filipche` canonicalises to
    `filipche`, so the lexicon merge compared two strings that should
    have been one and left sixteen mentions of the health minister on
    rows the product treats as unknown names.

    A report until `dry_run=false`. Rewriting the column every lookup
    depends on is not something to discover afterwards.
    """
    rows = db.query(Entity).order_by(Entity.id.asc()).all()
    stale = [
        row for row in rows
        if canonicalize(row.name) != (row.canonical_name or "")
    ]

    # What the table would look like afterwards: the unique key is
    # (canonical_name, entity_type), so two rows that disagreed only in
    # an unfolded letter become one row and one of them has to go.
    by_identity: dict[tuple, list[Entity]] = {}
    for row in rows:
        by_identity.setdefault(
            (canonicalize(row.name), row.entity_type), []
        ).append(row)
    collisions = {k: v for k, v in by_identity.items() if len(v) > 1}

    merges = []
    merged_away: set[int] = set()
    for identity, members in collisions.items():
        wanted = identity[0]
        survivor = sorted(
            members,
            key=lambda row: (
                # A row that already stores the canonical form the whole
                # group is heading for has to be the one that survives.
                # The key is unique, so at most one row can hold it, and
                # if that row were merged away instead it would keep
                # holding it as a hidden duplicate -- and rewriting the
                # survivor onto the same value would be refused by the
                # database. Preferring it costs nothing: the merge
                # approves whichever row survives.
                (row.canonical_name or "") != wanted,
                row.status != EntityStatus.APPROVED,
                -(row.total_mentions or 0),
                row.id,
            ),
        )[0]
        for row in members:
            if row.id == survivor.id:
                continue
            merged_away.add(row.id)
            merges.append({
                "source_id": row.id, "source_name": row.name,
                "source_status": row.status.value,
                "target_id": survivor.id, "target_name": survivor.name,
            })

    # Hidden duplicates keep the canonical form they were stored with.
    # Rewriting them would put two rows on one key, and nothing reads
    # the canonical name of a row the product no longer shows.
    rewritable = [row for row in stale if row.id not in merged_away]

    if not dry_run:
        for plan in merges:
            source = db.get(Entity, plan["source_id"])
            target = db.get(Entity, plan["target_id"])
            if source and target and source.id != target.id:
                _merge_entity_records(db, source, target)
        db.flush()
        for row in rewritable:
            row.canonical_name = canonicalize(row.name)
        db.commit()
        logger.info(
            "entities_recanonicalized",
            rewritten=len(rewritable), merged=len(merges), by=staff.email,
        )
    else:
        db.rollback()

    return {
        "dry_run": dry_run,
        "entities": len(rows),
        "stale": len(stale),
        "rewritten": len(rewritable),
        "merges": len(merges),
        # The whole plan is counted; this is only how much of it is
        # printed. Reporting the slice as the total is how a queue of
        # five hundred reads as twenty-five.
        "sample": [
            {
                "id": row.id, "name": row.name,
                "stored": row.canonical_name,
                "would_be": canonicalize(row.name),
            }
            for row in rewritable[:25]
        ],
        "merge_sample": merges[:25],
    }


@app.post("/api/v1/admin/entities/merge-lexicon-aliases")
def merge_lexicon_alias_entities(
    country_code: str = "mk",
    limit: int = Query(default=100, ge=1, le=500),
    dry_run: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Merge stored alias entities into their curated lexicon canonical entity."""
    path = settings.countries_dir.parent / "entities" / f"{_code_to_filename(country_code)}.yaml"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Entity lexicon not found")
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    alias_to_target: dict[str, str] = {}
    for item in data.get("entities", []):
        target_name = str(item.get("name", "")).strip()
        if not target_name:
            continue
        target_canonical = EntityExtractor._canonicalize(target_name)
        for alias in item.get("aliases", []) or []:
            alias_canonical = EntityExtractor._canonicalize(alias_value(alias))
            if alias_canonical and alias_canonical != target_canonical:
                alias_to_target[alias_canonical] = target_canonical
    alias_to_target.update({
        "shkup": "\u0441\u043a\u043e\u043f\u0458\u0435",
        "tetove": "\u0442\u0435\u0442\u043e\u0432\u043e",
        "tetov\u00eb": "\u0442\u0435\u0442\u043e\u0432\u043e",
        "tetov\u00ebs": "\u0442\u0435\u0442\u043e\u0432\u043e",
        "rusia": "\u0440\u0443\u0441\u0438\u0458\u0430",
        "shba": "\u0441\u0430\u0434",
    })

    def resolve_target(canonical: str) -> str:
        seen = set()
        while canonical in alias_to_target and canonical not in seen:
            seen.add(canonical)
            canonical = alias_to_target[canonical]
        return canonical

    actions = []
    for alias_canonical, raw_target_canonical in alias_to_target.items():
        if len(actions) >= limit:
            break
        target_canonical = resolve_target(raw_target_canonical)
        if alias_canonical == target_canonical:
            continue
        target = (
            db.query(Entity)
            .filter(Entity.canonical_name == target_canonical, Entity.status != EntityStatus.HIDDEN)
            .order_by(desc(Entity.total_mentions))
            .first()
        )
        if not target:
            continue
        sources = (
            db.query(Entity)
            .filter(
                Entity.canonical_name == alias_canonical,
                Entity.id != target.id,
                Entity.status != EntityStatus.HIDDEN,
            )
            .order_by(desc(Entity.total_mentions))
            .all()
        )
        for source in sources:
            if len(actions) >= limit:
                break
            actions.append({
                "source_id": source.id,
                "source_name": source.name,
                "source_mentions": source.total_mentions,
                "target_id": target.id,
                "target_name": target.name,
                "target_mentions_before": target.total_mentions,
            })
            if not dry_run:
                _merge_entity_records(db, source, target)

    if not dry_run:
        db.commit()
    return {
        "country_code": country_code,
        "dry_run": dry_run,
        "checked_aliases": len(alias_to_target),
        "merged": 0 if dry_run else len(actions),
        "planned": len(actions),
        "actions": actions[:50],
    }


@app.get("/api/v1/entities/{entity_id}/related")
def get_related_entities(
    entity_id: int,
    limit: int = Query(default=12, le=50),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Get entities that frequently appear in the same articles."""
    entity = db.get(Entity, entity_id)
    if not is_client_publishable_entity(entity):
        raise HTTPException(status_code=404, detail="Entity not found")

    article_ids = select(EntityMention.article_id).where(
        EntityMention.entity_id == entity_id
    )

    rows = (
        db.query(
            Entity.id,
            Entity.name,
            Entity.entity_type,
            func.count(func.distinct(EntityMention.article_id)).label("shared_articles"),
            func.sum(EntityMention.mention_count).label("mention_count"),
        )
        .join(EntityMention, EntityMention.entity_id == Entity.id)
        .filter(
            EntityMention.article_id.in_(article_ids),
            Entity.id != entity_id,
            client_publishable_entity_filter(),
        )
        .group_by(Entity.id, Entity.name, Entity.entity_type)
        .order_by(desc("shared_articles"), desc("mention_count"))
        .limit(limit)
        .all()
    )

    return [
        {
            "entity_id": row.id,
            "name": row.name,
            "entity_type": row.entity_type.value,
            "shared_articles": row.shared_articles,
            "mention_count": row.mention_count or 0,
        }
        for row in rows
    ]


@app.get("/api/v1/entities/{entity_id}/briefing")
def get_entity_briefing(
    entity_id: int,
    days: int = Query(default=90, le=365),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Entity dossier briefing with timeline, source coverage, evidence, and copy text."""
    entity = db.get(Entity, entity_id)
    if not is_client_publishable_entity(entity):
        raise HTTPException(status_code=404, detail="Entity not found")

    since = utc_now() - datetime.timedelta(days=days)
    date_column = func.coalesce(Article.published_at, Article.fetched_at, Article.ingested_at)
    rows = (
        db.query(EntityMention, Article, Source)
        .join(Article, Article.id == EntityMention.article_id)
        .join(Source, Source.id == Article.source_id)
        .filter(EntityMention.entity_id == entity_id)
        .filter(active_article_filter())
        .filter(date_column >= since)
        .order_by(date_column.desc())
        .limit(80)
        .all()
    )
    articles = [article for _, article, _ in rows if is_client_usable_article(article)]
    timeline: dict[str, dict] = {}
    source_stats: dict[str, dict] = {}
    sentiment_scores = []
    for mention, article, source in rows:
        article_date = article.published_at or article.fetched_at or article.ingested_at
        if article_date:
            day = article_date.strftime("%Y-%m-%d")
            timeline.setdefault(day, {"date": day, "mentions": 0, "articles": set()})
            timeline[day]["mentions"] += mention.mention_count or 1
            timeline[day]["articles"].add(article.id)
        source_key = source.name if source else "Unknown"
        source_stats.setdefault(source_key, {
            "source_name": source_key,
            "source_type": source.source_type if source else "unknown",
            "reliability_score": source.reliability_score if source else None,
            "article_count": 0,
            "mention_count": 0,
        })
        source_stats[source_key]["article_count"] += 1
        source_stats[source_key]["mention_count"] += mention.mention_count or 1
        if mention.sentiment_score is not None:
            sentiment_scores.append(mention.sentiment_score)

    timeline_rows = [
        {
            "date": row["date"],
            "mentions": row["mentions"],
            "article_count": len(row["articles"]),
        }
        for row in sorted(timeline.values(), key=lambda item: item["date"])
    ]
    source_rows = sorted(
        source_stats.values(),
        key=lambda item: (item["article_count"], item["mention_count"]),
        reverse=True,
    )[:10]
    related = get_related_entities(entity_id, limit=8, db=db)
    evidence_brief = build_evidence_brief(articles, limit=6)
    article_ids = [article.id for article in articles]
    story_clusters = []
    if article_ids:
        clusters = (
            db.query(StoryCluster)
            .join(StoryClusterArticle, StoryClusterArticle.cluster_id == StoryCluster.id)
            .filter(StoryClusterArticle.article_id.in_(article_ids))
            .order_by(
                StoryCluster.source_count.desc(),
                StoryCluster.article_count.desc(),
                StoryCluster.last_published_at.desc().nullslast(),
            )
            .limit(8)
            .all()
        )
        seen_cluster_ids = set()
        for cluster in clusters:
            if cluster.id in seen_cluster_ids:
                continue
            seen_cluster_ids.add(cluster.id)
            story_clusters.append(_story_cluster_to_response(cluster))
    avg_sentiment = round(sum(sentiment_scores) / max(len(sentiment_scores), 1), 4)
    sentiment_label = "positive" if avg_sentiment > 0.05 else "negative" if avg_sentiment < -0.05 else "neutral"
    # What the archive holds about this name, over its whole span rather
    # than the requested window. The window figure below reads as a
    # finding about N days, which is only true if the archive covers N
    # days for this name.
    history = build_entity_history(
        [
            date
            for (date,) in db.query(
                func.coalesce(Article.published_at, Article.fetched_at, Article.ingested_at)
            )
            .join(EntityMention, EntityMention.article_id == Article.id)
            .filter(EntityMention.entity_id == entity.id)
            .all()
        ],
        utc_now(),
        corpus_start=db.query(func.min(func.coalesce(
            Article.published_at, Article.fetched_at, Article.ingested_at
        ))).scalar(),
    )
    # Measured in days from the first stored mention. Months would round
    # a two-week record to zero and an `or days` fallback then read as
    # full coverage, which is the opposite of the truth at the one point
    # it matters most.
    held_days = (
        (utc_now() - history["first_seen"]).days
        if history["first_seen"] else 0
    )
    headline = f"{entity.name}: {len(articles)} recent sourced articles across {len(source_rows)} sources"
    summary = (
        f"{entity.name} appears as a {corrected_entity_type(entity.name, entity.entity_type.value)} "
        f"with {entity.total_mentions} stored mentions. In the last {days} days, the dossier found "
        f"{len(articles)} usable articles and an overall {sentiment_label} sentiment signal. "
        + (
            f"The archive only holds {held_days} day(s) for this name, so the window "
            f"above is longer than the record."
            if held_days < days else
            "The archive covers this name for the whole window."
        )
    )
    recommended_actions = [
        "Use source-backed article titles as evidence; do not infer facts beyond the articles.",
        "Check the mention timeline before making claims about momentum or escalation.",
        "Verify dates, names, numbers, and legal claims against original URLs before external use.",
    ]
    if related:
        recommended_actions.append("Review connected entities before preparing a response or briefing.")
    if any(cluster["status"] == "single_source" for cluster in story_clusters):
        recommended_actions.append("Treat single-source connected stories as unverified until another source confirms them.")
    if any(cluster["status"] == "validated" for cluster in story_clusters):
        recommended_actions.append("Use validated story clusters as stronger evidence, but still cite original URLs.")
    copy_text = _entity_brief_copy_text(entity.name, summary, evidence_brief, related, recommended_actions)
    return {
        "entity": _entity_to_response(entity),
        "generated_at": utc_now(),
        "period_days": days,
        "headline": headline,
        "summary": summary,
        "sentiment": {
            "score": avg_sentiment,
            "label": sentiment_label,
            "scored_mentions": len(sentiment_scores),
        },
        "history": history,
        "mention_timeline": timeline_rows,
        "source_coverage": source_rows,
        "connected_entities": related,
        "story_clusters": story_clusters,
        "evidence_brief": evidence_brief,
        "source_articles": [article_to_response(article) for article in articles[:20]],
        "recommended_actions": recommended_actions,
        "copy_text": copy_text,
    }


@app.post("/api/v1/entities/{entity_id}/briefing/report", response_model=ReportResponse)
def generate_entity_briefing_report(
    entity_id: int,
    days: int = Query(default=90, le=365),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Generate a PDF dossier for a single entity profile."""
    entity = db.get(Entity, entity_id)
    if not is_client_publishable_entity(entity):
        raise HTTPException(status_code=404, detail="Entity not found")

    payload = jsonable_encoder(get_entity_briefing(entity_id, days, db))
    generator = BriefingExportGenerator(settings.reports_dir)
    filepath = generator.generate_entity_briefing(payload)
    date_to = utc_now()
    date_from = date_to - datetime.timedelta(days=days)
    article_count = len(payload.get("source_articles") or payload.get("evidence_brief") or [])
    report = Report(
        title=f"Entity Dossier - {entity.name}",
        country_code="mk",
        format=ReportFormat.PDF,
        categories_filter={
            "type": "entity_briefing",
            "entity_id": entity_id,
        },
        date_from=date_from,
        date_to=date_to,
        file_path=str(filepath),
        article_count=article_count,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return ReportResponse(
        report_id=report.id,
        file_path=str(filepath),
        article_count=report.article_count,
        categories=["entity_briefing"],
        date_range=f"{date_from.strftime('%Y-%m-%d')} to {date_to.strftime('%Y-%m-%d')}",
    )


@app.get("/api/v1/trends", response_model=list[TrendingEntity])
def get_trends(
    days: int = Query(default=7, le=90),
    entity_type: Optional[str] = None,
    country_code: Optional[str] = None,
    limit: int = Query(default=20, le=50),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Get trending entities."""
    search = SearchEngine(db)
    etype = EntityType(entity_type) if entity_type else None
    trending = search.get_trending_entities(
        days=days, entity_type=etype,
        limit=limit, country_code=country_code,
    )
    return [TrendingEntity(**t) for t in trending]


# ── Routes: Categories ───────────────────────────────────────────────

@app.get("/api/v1/topics/briefing")
def get_topic_briefing(
    q: str = Query(..., min_length=2),
    days: int = Query(default=90, le=365),
    country_code: Optional[str] = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Research view for a topic across dates, sources, entities, and evidence."""
    date_to = utc_now()
    date_from = date_to - datetime.timedelta(days=days)
    search = SearchEngine(db)
    result = search.search_articles(SearchFilters(
        query=q,
        country_code=country_code,
        date_from=date_from,
        date_to=date_to,
        date_basis="published",
        limit=80,
        offset=0,
    ))
    articles = [article for article in result["articles"] if is_client_usable_article(article)]
    timeline: dict[str, dict] = {}
    source_stats: dict[str, dict] = {}
    entity_stats: dict[int, dict] = {}

    for article in articles:
        article_date = article.published_at or article.fetched_at or article.ingested_at
        if article_date:
            day = article_date.strftime("%Y-%m-%d")
            timeline.setdefault(day, {"date": day, "article_count": 0, "source_ids": set()})
            timeline[day]["article_count"] += 1
            timeline[day]["source_ids"].add(article.source_id)

        source = article.source
        source_key = source.name if source else "Unknown"
        source_stats.setdefault(source_key, {
            "source_name": source_key,
            "source_type": source.source_type if source else "unknown",
            "reliability_score": source.reliability_score if source else None,
            "article_count": 0,
            "latest_at": None,
        })
        source_stats[source_key]["article_count"] += 1
        latest_at = source_stats[source_key]["latest_at"]
        if article_date and (latest_at is None or article_date > latest_at):
            source_stats[source_key]["latest_at"] = article_date

        for mention in article.entity_mentions:
            entity = mention.entity
            if (
                not is_client_publishable_entity(entity)
                or not is_likely_entity_name(entity.name, entity.entity_type.value)
            ):
                continue
            entity_stats.setdefault(entity.id, {
                "entity_id": entity.id,
                "name": entity.name,
                "entity_type": corrected_entity_type(entity.name, entity.entity_type.value),
                "mention_count": 0,
                "article_ids": set(),
            })
            entity_stats[entity.id]["mention_count"] += mention.mention_count or 1
            entity_stats[entity.id]["article_ids"].add(article.id)

    timeline_rows = [
        {
            "date": item["date"],
            "article_count": item["article_count"],
            "source_count": len(item["source_ids"]),
        }
        for item in sorted(timeline.values(), key=lambda row: row["date"])
    ]
    source_rows = sorted(
        source_stats.values(),
        key=lambda item: (item["article_count"], item.get("reliability_score") or 0),
        reverse=True,
    )[:12]
    entity_rows = []
    for item in entity_stats.values():
        item["article_count"] = len(item.pop("article_ids"))
        entity_rows.append(item)
    entity_rows = sorted(
        entity_rows,
        key=lambda item: (item["article_count"], item["mention_count"]),
        reverse=True,
    )[:12]

    source_count = len(source_stats)
    status = "single_source"
    if source_count >= 5:
        status = "validated"
    elif source_count >= 2:
        status = "multi_source"
    headline = f"{q}: {len(articles)} articles across {source_count} sources"
    summary = (
        f"The stored coverage for '{q}' has {len(articles)} usable articles in the last {days} days. "
        f"Source validation status is {status.replace('_', ' ')}. Use the timeline and source trail "
        "to separate what is widely reported from what still needs independent confirmation."
    )
    recommended_actions = [
        "Use multi-source items first when briefing a client or preparing public remarks.",
        "Treat single-source items as leads until independently verified.",
        "Check exact dates, numbers, names, and legal claims in original URLs before external use.",
    ]
    if source_count <= 1 and articles:
        recommended_actions.insert(0, "Do not present this as broadly confirmed; current stored coverage is single-source.")

    return {
        "query": q,
        "generated_at": utc_now(),
        "period_days": days,
        "country_code": country_code,
        "headline": headline,
        "summary": summary,
        "validation_status": status,
        "article_count": len(articles),
        "source_count": source_count,
        "timeline": timeline_rows,
        "source_coverage": source_rows,
        "top_entities": entity_rows,
        "evidence_brief": build_evidence_brief(articles, limit=6),
        "recent_articles": [article_to_response(article) for article in articles[:12]],
        "recommended_actions": recommended_actions,
    }


@app.get("/api/v1/categories", response_model=list[CategoryStats])
def get_categories(
    days: int = Query(default=7, le=90),
    country_code: Optional[str] = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Get article counts per category."""
    search = SearchEngine(db)
    stats = search.get_category_stats(days=days, country_code=country_code)
    return [CategoryStats(**s) for s in stats]


@app.get("/api/v1/narratives")
def get_narratives(
    days: int = Query(default=30, le=365),
    country_code: Optional[str] = None,
    client_id: Optional[int] = None,
    limit: int = Query(default=12, le=50),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Detect high-level political narratives across articles/posts."""
    since = utc_now() - datetime.timedelta(days=days)
    date_column = func.coalesce(
        Article.published_at, Article.fetched_at, Article.ingested_at
    )
    query = (
        db.query(Article)
        .join(Source, Source.id == Article.source_id)
        .filter(active_article_filter())
        .filter(date_column >= since)
    )
    if country_code:
        query = query.filter(Source.country_code == country_code)

    if client_id:
        _authorize_client_access(user, client_id)
        client = _get_client_or_404(db, client_id)
        watchlist = _dedupe_watchlist_items(
            db.query(ClientWatchlistItem)
            .filter(ClientWatchlistItem.client_id == client_id)
            .all()
        )
        articles = matching_watchlist_articles(
            db, client, watchlist, since, limit=500
        )
    else:
        articles = query.order_by(date_column.desc()).limit(500).all()

    narrative_stats: dict[str, dict] = {}
    for article in articles:
        text_value = f"{article.title} {article.content or ''}".lower()
        narratives = _narrative_categories(text_value)
        if not narratives:
            continue

        event_at = article.published_at or article.fetched_at or article.ingested_at
        source_name = article.source.name if article.source else "Unknown"
        for narrative in narratives:
            stats = narrative_stats.setdefault(narrative, {
                "narrative": narrative,
                "article_count": 0,
                "source_count": 0,
                "sources": set(),
                "latest_at": None,
                "examples": [],
            })
            stats["article_count"] += 1
            stats["sources"].add(source_name)
            stats["source_count"] = len(stats["sources"])
            if event_at and (stats["latest_at"] is None or event_at > stats["latest_at"]):
                stats["latest_at"] = event_at
            if len(stats["examples"]) < 3:
                stats["examples"].append({
                    "article_id": article.id,
                    "title": article.title,
                    "url": article.url,
                    "source_name": source_name,
                    "published_at": article.published_at.isoformat() if article.published_at else None,
                })

    rows = []
    for stats in narrative_stats.values():
        rows.append({
            "narrative": stats["narrative"],
            "article_count": stats["article_count"],
            "source_count": stats["source_count"],
            "latest_at": stats["latest_at"].isoformat() if stats["latest_at"] else None,
            "examples": stats["examples"],
        })

    return sorted(
        rows,
        key=lambda row: (row["article_count"], row["source_count"]),
        reverse=True,
    )[:limit]


@app.get("/api/v1/story-clusters")
def list_story_clusters(
    days: int = Query(default=14, le=90),
    country_code: str = "mk",
    status: Optional[str] = None,
    limit: int = Query(default=20, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """List same-story clusters with cross-source validation signals."""
    since = utc_now() - datetime.timedelta(days=days)
    query = (
        db.query(StoryCluster)
        .filter(StoryCluster.country_code == country_code)
        .filter(
            (StoryCluster.last_published_at >= since)
            | (StoryCluster.last_published_at == None)
        )
    )
    if status:
        query = query.filter(StoryCluster.status == status)
    clusters = (
        query.order_by(
            StoryCluster.source_count.desc(),
            StoryCluster.article_count.desc(),
            StoryCluster.last_published_at.desc().nullslast(),
        )
        .limit(limit)
        .all()
    )
    return [_story_cluster_to_response(cluster) for cluster in clusters]


@app.get("/api/v1/story-spread")
def list_story_spread(
    days: int = Query(default=7, le=90),
    country_code: str = "mk",
    limit: int = Query(default=12, le=50),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Rank stories by original-source spread and aggregator amplification."""
    since = utc_now() - datetime.timedelta(days=days)
    clusters = (
        db.query(StoryCluster)
        .filter(StoryCluster.country_code == country_code)
        .filter(
            (StoryCluster.last_published_at >= since)
            | (StoryCluster.last_published_at == None)
        )
        .order_by(
            StoryCluster.source_count.desc(),
            StoryCluster.article_count.desc(),
            StoryCluster.last_published_at.desc().nullslast(),
        )
        .limit(limit * 3)
        .all()
    )
    rows = []
    for cluster in clusters:
        item = _story_cluster_to_response(cluster)
        spread_hours = item.get("spread_hours") or 24
        velocity = round(item["article_count"] / max(1, spread_hours), 2)
        spread_score = (
            item["original_source_count"] * 12
            + item["aggregator_source_count"] * 4
            + item["high_reliability_source_count"] * 5
            + min(12, item["article_count"])
            + min(10, velocity * 2)
        )
        item["spread_score"] = round(spread_score, 1)
        item["spread_velocity"] = velocity
        item["spread_label"] = (
            "validated_spread" if item["status"] == "validated"
            else "multi_source_spread" if item["original_source_count"] >= 2
            else "aggregator_seen" if item["aggregator_source_count"]
            else "single_source"
        )
        rows.append(item)
    rows.sort(key=lambda row: (row["spread_score"], row["last_published_at"] or ""), reverse=True)
    return {
        "country_code": country_code,
        "period_days": days,
        "generated_at": utc_now().isoformat(),
        "stories": rows[:limit],
        "summary": {
            "validated": len([row for row in rows if row["status"] == "validated"]),
            "multi_source": len([row for row in rows if row["original_source_count"] >= 2]),
            "aggregator_indexed": len([row for row in rows if row["aggregator_source_count"] > 0]),
            "single_source": len([row for row in rows if row["status"] == "single_source"]),
        },
    }


@app.get("/api/v1/risk/political", response_model=PoliticalRiskResponse)
def get_political_risk(
    country_code: str = "mk",
    days: int = Query(default=7, le=90),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Country-wide political/media risk score."""
    result = PoliticalRiskScorer(db).country_risk(country_code=country_code, days=days)
    return PoliticalRiskResponse(
        score=result.score,
        level=result.level,
        drivers=result.drivers,
        breakdown=result.breakdown,
        metrics=result.metrics,
        items=result.items,
        events=result.events,
        alert_suggestions=result.alert_suggestions,
    )


@app.get("/api/v1/briefs/daily")
def get_daily_intelligence_brief(
    country_code: str = "mk",
    days: int = Query(default=1, le=30),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """One-page daily intelligence brief for dashboards, email, and PDF."""
    since = utc_now() - datetime.timedelta(days=days)
    risk = PoliticalRiskScorer(db).country_risk(country_code=country_code, days=max(days, 7))
    clusters = (
        db.query(StoryCluster)
        .filter(StoryCluster.country_code == country_code)
        .filter(
            (StoryCluster.last_published_at >= since)
            | (StoryCluster.last_published_at == None)
        )
        .order_by(
            StoryCluster.source_count.desc(),
            StoryCluster.article_count.desc(),
            StoryCluster.last_published_at.desc().nullslast(),
        )
        .limit(5)
        .all()
    )
    search = SearchEngine(db)
    trends = search.get_trending_entities(days=max(days, 7), country_code=country_code, limit=5)
    articles = (
        db.query(Article)
        .join(Source, Source.id == Article.source_id)
        .filter(Source.country_code == country_code)
        .filter(func.coalesce(Article.published_at, Article.fetched_at, Article.ingested_at) >= since)
        .order_by(func.coalesce(Article.published_at, Article.fetched_at, Article.ingested_at).desc())
        .limit(8)
        .all()
    )
    narratives = get_narratives(days=max(days, 7), country_code=country_code, limit=5, db=db)
    headline = _brief_headline(risk.level, clusters, trends)
    recommended_actions = _brief_recommended_actions(risk, clusters)
    return {
        "country_code": country_code,
        "generated_at": utc_now(),
        "period_days": days,
        "headline": headline,
        "risk": {
            "score": risk.score,
            "level": risk.level,
            "drivers": risk.drivers[:5],
            "breakdown": risk.breakdown,
            "metrics": risk.metrics,
            "events": risk.events[:5],
            "alert_suggestions": risk.alert_suggestions,
        },
        "validated_stories": [_story_cluster_to_response(cluster) for cluster in clusters],
        "trending_entities": trends,
        "narratives": narratives,
        "top_articles": [article_to_response(article) for article in articles],
        "recommended_actions": recommended_actions,
    }


@app.get("/api/v1/briefs/weekly")
def get_public_weekly_brief(
    country_code: str = "mk",
    language: str = Query(
        default="mk",
        description=(
            "The reader's language. The brief is stored once and its "
            "prose rendered on the way out, so one brief serves all "
            "three and a wording fix reaches the ones already written."
        ),
    ),
    db: Session = Depends(get_db),
):
    """The free weekly brief. The one endpoint here with no bearer token.

    That is deliberate and it is the product decision in
    docs/PRODUCT_DIRECTION.md section 5: a weekly "what happened, with
    sources" that a reader can forward is the cheapest way this product
    gets its next client, and a newsletter behind a login is not
    forwarded.

    It **reads** a stored brief and never composes one. Composition
    costs a model call, and an unauthenticated route that triggers one
    is a bill anybody on the internet can run up; the brief is written
    once a week by the scheduler, or by an operator through the admin
    route below.

    What it serves is what would be in the email: headlines, outlets,
    how widely each story was carried, and links to the portals. No
    client, no watchlist, and no entity that has not been approved.
    """
    stored = weekly_brief.latest(db, country_code=country_code)
    if not stored:
        raise HTTPException(
            status_code=404,
            detail=(
                "No weekly brief has been published yet. It is written on "
                "Sunday evening."
            ),
        )
    payload = dict(stored.payload or {})
    # The stored English stays underneath; the reader's language is
    # laid over it. Anything that is not ours to translate -- the
    # story titles, which are the outlets' own headlines, and the
    # citations -- comes through untouched.
    rendered = weekly_brief_text.rendered(payload, language)
    return {
        "id": stored.id,
        "title": stored.title,
        "country_code": stored.country_code,
        "published_at": stored.updated_at or stored.created_at,
        **payload,
        **rendered,
    }


@app.post("/api/v1/admin/briefs/weekly")
def compose_weekly_brief(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Write this week's brief now, rather than waiting for Sunday.

    Re-running replaces the brief for the same week instead of adding
    a second one, so an operator who fixes a source and runs it again
    does not leave two briefs with no way to tell which is current.
    """
    brief = weekly_brief.compose(db, country_code=country_code)
    stored = weekly_brief.store(db, brief)
    db.commit()
    logger.info(
        "weekly_brief_composed",
        country_code=country_code,
        stories=len(brief.stories),
        mode=brief.generation.get("mode"),
    )
    return {
        "id": stored.id,
        "title": stored.title,
        "stories": len(brief.stories),
        "generation": brief.generation,
        "window": brief.window.as_dict(),
    }


# ── The weekly brief as a newsletter ──────────────────────────────────
#
# Four public routes, and every one of them is about somebody who does
# not have an account here. The reasoning that shaped them is in
# src/delivery/brief_email.py; what matters at this layer is that none
# of them needs a bearer token, and that none of them tells a caller
# anything about who is on the list.

SUBSCRIBE_WINDOW_MINUTES = 60
SUBSCRIBE_MAX_PER_WINDOW = 5


def _subscribe_throttle_key(request: Request) -> str:
    host = request.client.host if request.client else "unknown"
    return f"brief-subscribe:{host}"


def _brief_page(title: str, body: str, *, status_code: int = 200) -> Response:
    """A page for somebody reading mail, not a JSON body.

    These two links are clicked from an inbox by a person. Answering
    them with `{"status": "ok"}` is answering a human with a machine's
    sentence.
    """
    return Response(
        content=(
            "<!doctype html><html><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<meta name=\"robots\" content=\"noindex\">"
            f"<title>{html.escape(title)}</title></head>"
            "<body style=\"margin:0;padding:48px 16px;background:#faf9f7;"
            "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;"
            "color:#1c1917\">"
            "<div style=\"max-width:30rem;margin:0 auto\">"
            f"<h1 style=\"font-size:19px;line-height:1.35\">{html.escape(title)}</h1>"
            f"{body}</div></body></html>"
        ),
        media_type="text/html; charset=utf-8",
        status_code=status_code,
    )


@app.post("/api/v1/briefs/weekly/subscribe")
def subscribe_to_weekly_brief(
    payload: BriefSubscribeRequest,
    http_request: Request,
    db: Session = Depends(get_db),
):
    """Ask for the free weekly brief. Nothing is sent until it is confirmed.

    The answer is the same sentence whatever happened -- new address,
    address already on the list, address that unsubscribed last year,
    address that is not an address. That is not politeness. This form
    is public and unauthenticated, and an answer that distinguished
    those cases would turn it into a way to ask "is this journalist on
    the list?", which in this country is a question about somebody's
    politics.
    """
    same_answer = {
        "status": "pending",
        "message": (
            "If that address can receive mail, a confirmation has been "
            "sent to it. The brief starts arriving once the link in it "
            "is clicked."
        ),
    }

    key = _subscribe_throttle_key(http_request)
    if _login_retry_after(db, key) > 0:
        # Counted per address in the database, like failed logins, so
        # that it survives a restart and more than one worker.
        raise HTTPException(
            status_code=429,
            detail="Too many subscription requests. Please try again later.",
        )
    _record_login_failure(db, key)

    result = brief_email.subscribe(
        db,
        email=payload.email,
        language=payload.language or "mk",
        country_code=payload.country_code or "mk",
        ip=http_request.client.host if http_request.client else None,
        user_agent=http_request.headers.get("user-agent"),
    )
    if result.confirm_token is None or result.subscriber is None:
        # Invalid, or already confirmed. Both are silent on purpose.
        db.commit()
        return same_answer

    message = brief_email.confirmation_message(result.subscriber, result.confirm_token)
    try:
        transport = brief_email.smtp_transport() if settings.brief_email_enabled else None
        if transport is None:
            # Nothing can be sent, so nothing may be stored: a pending
            # row whose confirmation never went out is an address held
            # for no reason and a person who waits for a mail forever.
            db.rollback()
            logger.warning("brief_subscribe_refused_email_disabled")
            raise HTTPException(
                status_code=503,
                detail=(
                    "The weekly brief is not being emailed yet. Read it at "
                    "/api/v1/briefs/weekly."
                ),
            )
        try:
            transport.send(message)
        finally:
            transport.close()
    except HTTPException:
        raise
    except Exception as error:
        db.rollback()
        logger.error("brief_confirmation_send_failed", error=str(error))
        raise HTTPException(
            status_code=502,
            detail="The confirmation could not be sent. Please try again later.",
        )

    db.commit()
    logger.info("brief_subscribe_pending", country_code=result.subscriber.country_code)
    return same_answer


@app.get("/api/v1/briefs/weekly/confirm")
def confirm_weekly_brief_subscription(
    token: str = Query(default=""),
    db: Session = Depends(get_db),
):
    """The click that is the consent."""
    subscriber = brief_email.confirm(db, token)
    if subscriber is None:
        words = brief_email.chrome(brief_email.DEFAULT_LANGUAGE)
        return _brief_page(words["already"], "", status_code=404)
    db.commit()
    words = brief_email.chrome(subscriber.language)
    logger.info("brief_subscriber_confirmed", subscriber_id=subscriber.id)
    return _brief_page(
        words["confirmed"],
        f"<p style=\"font-size:13px;color:#57534e;line-height:1.6\">"
        f"{html.escape(subscriber.consent_text or '')}</p>",
    )


@app.get("/api/v1/briefs/weekly/unsubscribe")
def unsubscribe_page(
    token: str = Query(default=""),
    db: Session = Depends(get_db),
):
    """A button, not the act itself.

    A GET that unsubscribes is a GET that a mail provider's link
    scanner performs on the reader's behalf, and the reader is then
    off a list they never left. So the link in the message body opens
    this page and the button posts. The mail client's own unsubscribe
    control is the other route below, which posts directly, because a
    person pressing that button is unambiguous in a way a prefetch is
    not.
    """
    subscriber = (
        db.query(BriefSubscriber)
        .filter(
            BriefSubscriber.unsubscribe_token_hash == brief_email.hash_token(token)
        )
        .one_or_none()
        if token else None
    )
    words = brief_email.chrome(subscriber.language if subscriber else brief_email.DEFAULT_LANGUAGE)
    if subscriber is None:
        return _brief_page(words["already"], "", status_code=404)
    if subscriber.status == BriefSubscriberStatus.UNSUBSCRIBED:
        return _brief_page(words["unsubscribed"], "")
    return _brief_page(
        words["unsubscribe"],
        "<form method=\"post\" action=\"/api/v1/briefs/weekly/unsubscribe?token="
        + html.escape(quote(token, safe=""), quote=True)
        + "\"><button type=\"submit\" style=\"font:inherit;padding:10px 18px;"
        "border:0;border-radius:6px;background:#b45309;color:#fff;cursor:pointer\">"
        + html.escape(words["unsubscribe"])
        + "</button></form>",
    )


@app.post("/api/v1/briefs/weekly/unsubscribe")
def unsubscribe_from_weekly_brief(
    token: str = Query(default=""),
    db: Session = Depends(get_db),
):
    """One click, from the mail client's own button or from the page.

    The token is in the query string rather than the body because RFC
    8058 one-click posts a fixed body of its own and nothing else.
    """
    subscriber = brief_email.unsubscribe(db, token)
    if subscriber is None:
        words = brief_email.chrome(brief_email.DEFAULT_LANGUAGE)
        return _brief_page(words["already"], "", status_code=404)
    db.commit()
    words = brief_email.chrome(subscriber.language)
    logger.info("brief_subscriber_unsubscribed", subscriber_id=subscriber.id)
    return _brief_page(words["unsubscribed"], "")


@app.get("/api/v1/admin/briefs/weekly/subscribers")
def weekly_brief_subscriber_counts(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """How big the list is, not who is on it.

    An operator needs the number. Nobody needs a route that prints a
    political newsletter's subscriber addresses, and a route that
    exists is a route that leaks.
    """
    rows = (
        db.query(BriefSubscriber.status, func.count(BriefSubscriber.id))
        .filter(BriefSubscriber.country_code == (country_code or "mk").lower())
        .group_by(BriefSubscriber.status)
        .all()
    )
    counts = {status.value: 0 for status in BriefSubscriberStatus}
    for status, total in rows:
        counts[status.value if hasattr(status, "value") else str(status)] = total
    return {
        "country_code": country_code,
        "counts": counts,
        "email_enabled": settings.brief_email_enabled,
        "sender_identity_set": bool(settings.brief_email_sender_identity),
    }


@app.post("/api/v1/admin/briefs/weekly/send")
def send_weekly_brief_now(
    country_code: str = "mk",
    dry_run: bool = True,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Send this week's brief to the list.

    `dry_run` defaults to true, and that default is the point: this is
    the one route in the product that puts something in a stranger's
    inbox, and it should take a deliberate act to do it rather than a
    mistyped URL. A dry run composes every message in full -- headers,
    per-recipient unsubscribe tokens, both bodies -- and sends none,
    so what it reports is what would go out.
    """
    transport = brief_email.CollectingTransport() if dry_run else None
    report = brief_email.send_weekly_brief(
        db, country_code=country_code, transport=transport,
    )
    if dry_run:
        # A dry run must not look like a send afterwards.
        db.rollback()
    body = report.as_dict()
    body["dry_run"] = dry_run
    if dry_run and transport is not None:
        body["would_send"] = len(transport.messages)
        body["sample_subject"] = (
            transport.messages[0]["Subject"] if transport.messages else None
        )
    return body


@app.get("/api/v1/clients/{client_id}/access-log", response_model=ClientAccessLog)
def get_client_access_log(
    client_id: int,
    limit: int = Query(default=100, le=500),
    scope: str = Query(
        default="all",
        pattern="^(all|others)$",
        description=(
            "`others` drops the caller's own reads. A client's own page "
            "loads outnumber everything else by two orders of magnitude, "
            "so without this the row that matters falls off the end."
        ),
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Who read this client's data.

    The point of keeping the record is that the client can see it, and
    a political account asking "who at your company opened my file"
    should not have to ask a person. Reading it is itself a read of
    the account, so this request appears the next time the page is
    opened -- the row is written after the response, which is the
    correct behaviour for an audit log and not an oversight.

    A refused attempt is recorded against the client whose data was
    sought, not the account that tried: a political figure seeing
    "another account asked for your dashboard and was refused" is the
    whole value of keeping the record.
    """
    _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    # `user_id != user.id` is not the complement of `== user.id`:
    # a row with no user -- which is what a refused attempt by
    # somebody who was never authenticated looks like -- compares
    # NULL and is dropped by both. Measured: of the two reads worth
    # showing, `scope=others` returned one and silently lost the
    # refused one, which this endpoint's own docstring calls "the
    # whole value of keeping the record".
    mine = ClientDataAccess.user_id == user.id
    not_mine = or_(
        ClientDataAccess.user_id.is_(None),
        ClientDataAccess.user_id != user.id,
    )
    base = db.query(ClientDataAccess).filter(
        ClientDataAccess.client_id == client_id
    )
    listed = base if scope == "all" else base.filter(not_mine)
    rows = listed.order_by(ClientDataAccess.at.desc()).limit(limit).all()

    def _count(condition=None):
        query = db.query(func.count(ClientDataAccess.id)).filter(
            ClientDataAccess.client_id == client_id
        )
        if condition is not None:
            query = query.filter(condition)
        return int(query.scalar() or 0)

    total = _count()
    own_total = _count(mine)
    return ClientAccessLog(
        client_id=client_id,
        total=total,
        own_total=own_total,
        others_total=total - own_total,
        entries=[
            ClientAccessEntry(
                at=row.at,
                actor_role=row.actor_role,
                actor_name=row.user.name if row.user else None,
                route=row.route,
                method=row.method,
                status_code=row.status_code,
            )
            for row in rows
        ],
    )


@app.get("/api/v1/clients/{client_id}/risk", response_model=PoliticalRiskResponse)
def get_client_risk(
    client_id: int,
    days: int = Query(default=30, le=90),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Client-specific risk score from watchlist matches."""
    _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    result = PoliticalRiskScorer(db).client_risk(client_id=client_id, days=days)
    return PoliticalRiskResponse(
        score=result.score,
        level=result.level,
        drivers=result.drivers,
        breakdown=result.breakdown,
        metrics=result.metrics,
        items=result.items,
        events=result.events,
        alert_suggestions=result.alert_suggestions,
    )


@app.post("/api/v1/admin/story-clusters/rebuild")
def rebuild_story_clusters(
    country_code: str = "mk",
    days: int = Query(default=14, le=90),
    limit: int = Query(default=1000, le=5000),
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Rebuild story clusters after ingestion/reprocessing."""
    return StoryClusterer(db).rebuild(country_code=country_code, days=days, limit=limit)


# ── Routes: Reports ──────────────────────────────────────────────────

@app.get("/api/v1/admin/ingestion/runs")
def list_ingestion_runs(
    country_code: str = "mk",
    limit: int = Query(default=10, le=50),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """List recent ingestion runs with totals."""
    runs = (
        db.query(IngestionRun)
        .filter(IngestionRun.country_code == country_code)
        .order_by(IngestionRun.started_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": run.id,
            "country_code": run.country_code,
            "run_type": run.run_type,
            "status": run.status,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
            "total_sources": run.total_sources,
            "total_raw": run.total_raw,
            "total_new": run.total_new,
            "total_duplicate": run.total_duplicate,
            "total_duplicate_fuzzy": run.total_duplicate_fuzzy,
            "total_error": run.total_error,
            "notes": run.notes,
        }
        for run in runs
    ]


@app.get("/api/v1/admin/scheduler/status")
def get_scheduler_status(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Return inferred scheduler status, commands, and freshness signals."""
    run = (
        db.query(IngestionRun)
        .filter(IngestionRun.country_code == country_code)
        .order_by(IngestionRun.started_at.desc())
        .first()
    )
    interval = settings.ingestion_interval_minutes
    stale_minutes = None
    next_expected_at = None
    inferred_running = False
    status = "no_runs"
    if run:
        anchor = run.finished_at or run.started_at
        if anchor:
            stale_minutes = round((utc_now() - anchor).total_seconds() / 60)
            next_expected_at = anchor + datetime.timedelta(minutes=interval)
            inferred_running = run.status == "running" or stale_minutes <= interval * 2
        if run.status == "running":
            status = "running"
        elif inferred_running:
            status = "healthy"
        else:
            status = "stale"

    root = Path.cwd()
    # The console hands the operator a command to paste. It used to hand
    # everyone the PowerShell wrapper -- a `.ps1` and a "Task Manager" hint
    # on a machine with neither, where the only thing to do with it was
    # watch it fail. Ask the host what it is.
    process = _scheduler_process_status()
    if sys.platform.startswith("win"):
        command = f".\\scripts\\start_scheduler.ps1 -Country {country_code} -IntervalMinutes {interval} -NoEmail"
        local_stop_hint = (
            "Stop it with Stop Scheduler above, or end the process in Task Manager."
            " Its PID is in this file:"
        )
    else:
        command = operator_command(
            "scheduler.py",
            "--country", country_code, "--interval-minutes", str(interval), "--no-email",
        )
        local_stop_hint = "Stop it with Stop Scheduler above, or kill the PID in this file:"
    return {
        "country_code": country_code,
        "status": status,
        "inferred_running": inferred_running,
        "process": process,
        "heartbeat": _scheduler_heartbeat_status(),
        "interval_minutes": interval,
        "last_run_at": (run.finished_at or run.started_at).isoformat() if run else None,
        "last_run_status": run.status if run else None,
        "last_run_id": run.id if run else None,
        "next_expected_run_at": next_expected_at.isoformat() if next_expected_at else None,
        "stale_minutes": stale_minutes,
        "stale_warning": stale_minutes is None or stale_minutes > interval * 2,
        "start_command": command,
        "stop_hint": (
            "Start or stop the scheduler service through the container manager."
            if _IS_PRODUCTION else local_stop_hint
        ),
        "logs": {
            "stdout": str(root / "data" / "scheduler.out.log"),
            "stderr": str(root / "data" / "scheduler.err.log"),
        },
    }


def _is_caught_up_source(source) -> bool:
    """A source the crawl stopped early on because it was current.

    Read off a dict from the source-health payload or off a stat row.
    """
    if isinstance(source, dict):
        return bool(source.get("stopped_early")) or source.get("status") == "caught_up"
    return bool(getattr(source, "stopped_early", False)) or source.status == "caught_up"


def _processing_backlog(db: Session, country_code: str) -> dict:
    """Stored articles that have never been through the pipeline.

    Every operator signal this product has is about ingestion: did the
    scheduler run, did the sources answer, how many of what came back
    was new. None of them is about what happens next. An article is
    fetched and stored with `is_processed = False`, and until the
    pipeline reaches it, it has no entity mentions -- so it is invisible
    to attack detection, to the chat's entity signal, to the dashboard's
    connected entities, and to every alert that joins on a mention.

    On the corpus this product was measured against, 1,478 of 1,578
    stored articles had never been processed. Nothing said so. The
    dashboards counted articles, the ingestion screen was green, and
    the intelligence on top of them was reading six per cent of the
    corpus.
    """
    date_column = func.coalesce(
        Article.published_at, Article.fetched_at, Article.ingested_at
    )
    base = (
        db.query(Article)
        .join(Source, Source.id == Article.source_id)
        .filter(Source.country_code == country_code)
        .filter(active_article_filter())
    )
    stored = base.count()
    pending_query = base.filter(Article.is_processed == False)  # noqa: E712
    pending = pending_query.count()
    oldest = (
        pending_query.with_entities(func.min(date_column)).scalar()
        if pending else None
    )
    failed = base.filter(
        Article.is_processed == True,  # noqa: E712
        Article.processing_error != None,  # noqa: E711
    ).count()
    oldest_age_hours = None
    if oldest is not None:
        moment = oldest if isinstance(oldest, datetime.datetime) else None
        if moment is not None:
            oldest_age_hours = round(
                max(0.0, (utc_now() - moment).total_seconds() / 3600), 1
            )
    return {
        "stored": stored,
        "processed": stored - pending,
        "pending": pending,
        # The share a client's intelligence is actually built on.
        "processed_share": round((stored - pending) / stored, 3) if stored else 0.0,
        "oldest_pending_at": oldest.isoformat() if oldest is not None else None,
        "oldest_pending_age_hours": oldest_age_hours,
        "processing_errors": failed,
    }


@app.get("/api/v1/admin/live-ops")
def get_live_operations_status(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """One-screen operational readiness for scheduled ingestion."""
    scheduler = get_scheduler_status(country_code=country_code, db=db, _=_)
    source_health = list_ingestion_source_health(country_code=country_code, db=db, _=_)
    run = source_health.get("run") or {}
    source_summary = source_health.get("summary") or {}
    sources = source_health.get("sources") or []

    attention_sources = [
        source for source in sources if source.get("needs_attention")
    ]
    # The same definition the source-health summary uses. One counted
    # the stored status, the other the stopped_early flag, and both
    # numbers land on the operator's overview: it read "0 caught-up
    # sources" beside "1 caught up", which is the opposite of what
    # that signal is for -- it says duplicate stopping is working.
    caught_up_sources = [
        source for source in sources if _is_caught_up_source(source)
    ]
    duplicate_total = sum(
        source.get("duplicate_count", 0) + source.get("duplicate_fuzzy_count", 0)
        for source in sources
    )
    new_total = sum(source.get("new_count", 0) for source in sources)
    raw_total = sum(source.get("raw_count", 0) for source in sources)
    duplicate_rate = round(duplicate_total / raw_total, 3) if raw_total else 0

    backlog = _processing_backlog(db, country_code)

    recommendations = []
    if backlog["pending"]:
        recommendations.append(
            f"{backlog['pending']} stored article(s) have never been processed; "
            "entity mentions, attack detection and the chat see only the "
            f"{backlog['processed_share']:.0%} that have. "
            "Run scripts/reprocess_entities.py --apply."
        )
    if scheduler.get("stale_warning"):
        recommendations.append("Start the scheduler or run one ingestion cycle before relying on latest coverage.")
    if not scheduler.get("process", {}).get("running"):
        recommendations.append("Scheduler process is not currently running from the tracked PID file.")
    if attention_sources:
        recommendations.append("Open source failure drilldown for the highest-value sources needing attention.")
    if not caught_up_sources and raw_total:
        recommendations.append("Duplicate stopping has not triggered recently; watch for repeated full-source crawls.")
    if not recommendations:
        recommendations.append("Live operations look ready for continuous monitoring.")

    overall = "healthy"
    if scheduler.get("stale_warning") or attention_sources:
        overall = "watch"
    # A corpus the pipeline has not caught up with is not a healthy
    # screen, however well ingestion is going: what the client reads is
    # built from the processed share and nothing else.
    if backlog["pending"]:
        overall = "watch"
    if backlog["processed_share"] < 0.5 and backlog["stored"]:
        overall = "action_required"
    if not run or run.get("status") == "failed" or (scheduler.get("stale_warning") and not scheduler.get("process", {}).get("running")):
        overall = "action_required"

    return {
        "country_code": country_code,
        "overall": overall,
        "generated_at": utc_now().isoformat(),
        "target_interval_minutes": settings.ingestion_interval_minutes,
        "duplicate_stop_threshold": settings.stop_after_consecutive_duplicates,
        "scheduler": {
            "status": scheduler.get("status"),
            "process_running": scheduler.get("process", {}).get("running"),
            "heartbeat_healthy": scheduler.get("heartbeat", {}).get("healthy"),
            "heartbeat_age_minutes": scheduler.get("heartbeat", {}).get("age_minutes"),
            "stale_minutes": scheduler.get("stale_minutes"),
            "stale_warning": scheduler.get("stale_warning"),
            "next_expected_run_at": scheduler.get("next_expected_run_at"),
        },
        "last_run": run,
        "ingestion": {
            "raw_total": raw_total,
            "new_total": new_total,
            "duplicate_total": duplicate_total,
            "duplicate_rate": duplicate_rate,
            "caught_up_sources": len(caught_up_sources),
            "attention_sources": len(attention_sources),
            "healthy_sources": source_summary.get("healthy_count", 0),
            "rss_only_sources": source_summary.get("rss_only_count", 0),
        },
        "processing": backlog,
        "attention_sources": attention_sources[:8],
        "caught_up_sources": caught_up_sources[:8],
        "recommendations": recommendations,
    }


@app.post("/api/v1/admin/scheduler/start")
def start_scheduler(
    country_code: str = "mk",
    interval_minutes: Optional[int] = None,
    no_email: bool = True,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Start the local scheduler process and record a PID file."""
    blocked = _scheduler_control_error()
    if blocked:
        raise HTTPException(status_code=409, detail=blocked)
    current = _scheduler_process_status()
    if current["running"]:
        return {"status": "already_running", **current}

    root = settings.base_dir
    log_dir = root / "data"
    log_dir.mkdir(parents=True, exist_ok=True)
    out_log = log_dir / "scheduler.out.log"
    err_log = log_dir / "scheduler.err.log"
    interval = interval_minutes or settings.ingestion_interval_minutes
    command = [
        sys.executable,
        str(root / "scripts" / "scheduler.py"),
        "--country",
        country_code,
        "--interval-minutes",
        str(interval),
    ]
    if no_email:
        command.append("--no-email")

    with out_log.open("ab") as stdout, err_log.open("ab") as stderr:
        process = subprocess.Popen(
            command,
            cwd=str(root),
            stdout=stdout,
            stderr=stderr,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    _scheduler_pid_file().write_text(str(process.pid), encoding="utf-8")
    return {
        "status": "started",
        "pid": process.pid,
        "interval_minutes": interval,
        "stdout": str(out_log),
        "stderr": str(err_log),
    }


@app.post("/api/v1/admin/scheduler/stop")
def stop_scheduler(
    _: User = Depends(require_admin),
):
    """Stop the scheduler process recorded in the local PID file."""
    blocked = _scheduler_control_error()
    if blocked:
        raise HTTPException(status_code=409, detail=blocked)
    status = _scheduler_process_status()
    if not status["pid"]:
        return {"status": "not_running", **status}
    try:
        if status["running"]:
            if sys.platform.startswith("win"):
                subprocess.run(["taskkill", "/PID", str(status["pid"]), "/T", "/F"], check=False, capture_output=True)
            else:
                import os
                os.kill(status["pid"], signal.SIGTERM)
        _scheduler_pid_file().unlink(missing_ok=True)
        return {"status": "stopped", "pid": status["pid"]}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not stop scheduler: {exc}") from exc


@app.post("/api/v1/admin/scheduler/run-once")
def run_scheduler_once(
    country_code: str = "mk",
    _: User = Depends(require_admin),
):
    """Run one scheduler ingestion cycle in a background process."""
    root = settings.base_dir
    log_dir = root / "data"
    log_dir.mkdir(parents=True, exist_ok=True)
    out_log = log_dir / "scheduler.run_once.out.log"
    err_log = log_dir / "scheduler.run_once.err.log"
    command = [
        sys.executable,
        str(root / "scripts" / "scheduler.py"),
        "--country",
        country_code,
        "--run-once",
        "--no-email",
    ]
    # Taken before the spawn so the caller cannot miss a run that starts
    # immediately, and taken here rather than in the browser because the
    # two clocks are not the same one.
    requested_at = utc_now()
    with out_log.open("ab") as stdout, err_log.open("ab") as stderr:
        process = subprocess.Popen(
            command,
            cwd=str(root),
            stdout=stdout,
            stderr=stderr,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    return {
        "status": "started",
        "pid": process.pid,
        "requested_at": requested_at.isoformat(),
        "stdout": str(out_log),
        "stderr": str(err_log),
    }


@app.get("/api/v1/admin/ingestion/run-since")
def ingestion_run_since(
    since: datetime.datetime,
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Report what became of the ingestion run started after `since`.

    Starting a cycle from the dashboard spawns a detached process and
    returns at once, so the operator was told "started" and then nothing:
    no finish, no failure, no counts. This is the other half of that
    answer, polled by the caller until the run leaves `running`.

    It reports the first run that started at or after `since`, which is
    normally the one the caller asked for. A scheduled cycle that begins
    in the same moment would be reported instead; the run's id and
    run_type are returned so the caller can say which it is looking at.
    """
    run = (
        db.query(IngestionRun)
        .filter(
            IngestionRun.country_code == country_code,
            IngestionRun.started_at >= since,
        )
        .order_by(IngestionRun.started_at.asc())
        .first()
    )
    if run is None:
        # Either the process has not reached its first write yet, or it
        # died before it could. The caller decides when to stop waiting.
        return {"state": "pending", "since": since.isoformat(), "run": None}

    finished = run.status != "running"
    anchor = run.finished_at or utc_now()
    return {
        "state": "finished" if finished else "running",
        "since": since.isoformat(),
        "run": {
            "id": run.id,
            "run_type": run.run_type,
            "status": run.status,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
            "elapsed_seconds": max(0, round((anchor - run.started_at).total_seconds())),
            "total_sources": run.total_sources,
            "total_raw": run.total_raw,
            "total_new": run.total_new,
            "total_duplicate": run.total_duplicate + run.total_duplicate_fuzzy,
            "total_error": run.total_error,
            "notes": run.notes,
        },
    }


@app.get("/api/v1/admin/backups")
def list_backups(_: User = Depends(require_admin)):
    """List local database backups."""
    backup_dir = _backup_dir()
    backups = []
    # The cheap check only: it opens each file and counts rows, which
    # catches the truncated and empty cases a size and a timestamp
    # cannot. The full integrity check is the drill, run on demand.
    for path in sorted(backup_dir.glob("newsintel-*.db"), reverse=True)[:BACKUP_LISTING_LIMIT]:
        stat = path.stat()
        verification = verify_backup(path)
        backups.append({
            "filename": path.name,
            "path": str(path),
            "size_bytes": stat.st_size,
            "created_at": datetime.datetime.fromtimestamp(stat.st_mtime).isoformat(),
            "verified_status": backup_status(verification),
            "restorable": restorable_summary(verification),
            "counts": verification.get("counts") or {},
        })
    return {
        "database_url": settings.database_url,
        "backup_dir": str(backup_dir),
        "latest": backups[0] if backups else None,
        # The newest file that would restore, which after a corrupt or
        # unreadable backup is not the same as the newest file.
        "latest_restorable": next(
            (item for item in backups if is_structurally_sound(item["verified_status"])),
            None,
        ),
        "backups": backups[:20],
        "restore_note": (
            "For safety, restore is a manual operation: stop API/scheduler, copy the backup over data/newsintel.db, then restart."
            if settings.database_url.startswith("sqlite:///") else
            "For PostgreSQL, use pg_dump/pg_restore with your production credentials."
        ),
    }


@app.post("/api/v1/admin/backups/create")
def create_backup(_: User = Depends(require_admin)):
    """Create a timestamped local DB backup for SQLite deployments."""
    if not settings.database_url.startswith("sqlite:///"):
        raise HTTPException(status_code=400, detail="Automatic backup is only available for SQLite. Use pg_dump for PostgreSQL.")
    db_path = Path(settings.database_url.replace("sqlite:///", "", 1))
    if not db_path.exists():
        raise HTTPException(status_code=404, detail=f"Database file not found: {db_path}")
    backup_dir = _backup_dir()
    stamp = utc_now().strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"newsintel-{stamp}.db"
    # Two backups inside the same second would otherwise land on one
    # filename, overwriting a good file with one that is still being
    # written. Suffix rather than refuse: the operator asked for a copy.
    suffix = 2
    while target.exists():
        target = backup_dir / f"newsintel-{stamp}-{suffix}.db"
        suffix += 1
    # SQLite's own online backup, not a file copy: the API and scheduler
    # may be mid-write, and a copied file is only a database if it was
    # taken between transactions.
    try:
        created = create_sqlite_backup(db_path, target)
    except BackupError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    # Taken and then read back, so "created" means something was written
    # that opens, rather than that a file appeared.
    verification = verify_backup(target, full=True)
    return {
        "status": "created",
        **created,
        "verification": verification,
        "verified_status": backup_status(verification),
        "restorable": restorable_summary(verification),
    }


@app.post("/api/v1/admin/backups/verify")
def verify_backup_file(
    filename: str,
    _: User = Depends(require_admin),
):
    """Run the restore drill against one backup.

    The listing's cheap check opens a file and counts rows. This reads
    every page and asks SQLite whether the database is intact, which is
    the only thing that distinguishes a backup from a file of the right
    size. It does not restore anything.
    """
    backup = _backup_dir() / filename
    # Resolved before comparing, so a filename containing traversal
    # cannot reach a file outside the backup directory.
    if backup.parent.resolve() != _backup_dir().resolve() or not backup.exists():
        raise HTTPException(status_code=404, detail="Backup not found")
    verification = verify_backup(backup, full=True)
    return {
        "filename": filename,
        "verified_status": backup_status(verification),
        "restorable": restorable_summary(verification),
        "verification": verification,
        "note": (
            "This checks that the backup opens and is internally intact. It does not "
            "prove a restore into production will succeed; that still needs the "
            "manual steps in the restore plan."
        ),
    }


@app.post("/api/v1/admin/backups/restore-plan")
def backup_restore_plan(
    filename: str,
    _: User = Depends(require_admin),
):
    """Return safe manual restore steps for a selected backup."""
    backup = _backup_dir() / filename
    if not backup.exists() or backup.parent != _backup_dir():
        raise HTTPException(status_code=404, detail="Backup not found")
    db_path = (
        Path(settings.database_url.replace("sqlite:///", "", 1))
        if settings.database_url.startswith("sqlite:///") else None
    )
    return {
        "backup": str(backup),
        "database": str(db_path) if db_path else settings.database_url,
        "steps": [
            "Stop the scheduler from the Admin dashboard.",
            "Stop the API server.",
            f"Copy {backup} over {db_path or 'the production database using pg_restore'}.",
            "Restart the API server.",
            "Run scripts/smoke_test.py before re-enabling the scheduler.",
        ],
    }


@app.get("/api/v1/admin/clients/brief-readiness")
def list_client_brief_readiness(
    days: int = Query(default=1, le=30),
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Show whether each client has enough fresh coverage for a daily digest."""
    since = utc_now() - datetime.timedelta(days=days)
    clients = (
        db.query(Client)
        .filter(Client.is_active == True)
        .order_by(Client.name.asc())
        .all()
    )
    client_ids = [client.id for client in clients]
    watchlist_rows = (
        db.query(ClientWatchlistItem)
        .filter(ClientWatchlistItem.client_id.in_(client_ids))
        .order_by(ClientWatchlistItem.priority.asc())
        .all()
        if client_ids else []
    )
    watchlist_by_client: dict[int, list[ClientWatchlistItem]] = {}
    for item in watchlist_rows:
        watchlist_by_client.setdefault(item.client_id, []).append(item)
    countries = {client.country_code for client in clients}
    date_column = func.coalesce(
        Article.published_at, Article.fetched_at, Article.ingested_at
    )
    recent_articles = (
        db.query(Article)
        .options(joinedload(Article.source))
        .join(Source, Source.id == Article.source_id)
        .filter(Source.country_code.in_(countries))
        .filter(active_article_filter())
        .filter(date_column >= since)
        .order_by(date_column.desc())
        .limit(2000)
        .all()
        if countries else []
    )
    recent_article_ids = [article.id for article in recent_articles]
    entity_ids = {
        item.entity_id
        for item in watchlist_rows
        if item.entity_id
    }
    entity_article_pairs = (
        db.query(EntityMention.article_id, EntityMention.entity_id)
        .filter(
            EntityMention.article_id.in_(recent_article_ids),
            EntityMention.entity_id.in_(entity_ids),
        )
        .all()
        if recent_article_ids and entity_ids else []
    )
    article_entity_ids: dict[int, set[int]] = {}
    for article_id, entity_id in entity_article_pairs:
        article_entity_ids.setdefault(article_id, set()).add(entity_id)

    rows = []
    for client in clients:
        watchlist = _dedupe_watchlist_items(
            watchlist_by_client.get(client.id, [])
        )
        articles = [
            article
            for article in recent_articles
            if article.source
            and article.source.country_code == client.country_code
            and _readiness_article_matches(
                article,
                watchlist,
                article_entity_ids.get(article.id, set()),
            )
        ][:20]
        source_count = len({article.source_id for article in articles})
        attack_article_count = sum(
            1
            for article in articles
            if _contains_attack_language(
                f"{article.title or ''} {(article.content or '')[:1500]}"
            )
        )
        risk_signal_count = 1 if attack_article_count else 0
        high_risk = (
            1
            if attack_article_count >= 2 and source_count >= 2
            else 0
        )
        ready = len(articles) >= 3 or bool(risk_signal_count)
        rows.append({
            "client_id": client.id,
            "client_name": client.name,
            "client_type": client.client_type.value,
            "plan": client.plan.value,
            "watchlist_items": len(watchlist),
            "matched_articles": len(articles),
            "source_count": source_count,
            "risk_items": risk_signal_count,
            "high_risk_items": high_risk,
            "ready": ready,
            "status": "ready" if ready else "thin",
            "recommendation": (
                "Ready to send: review evidence and copy/export the client brief."
                if ready else
                "Not enough fresh watchlist coverage; broaden watchlist or wait for next ingestion."
            ),
        })
    return rows


def _readiness_article_matches(
    article: Article,
    watchlist: list[ClientWatchlistItem],
    mentioned_entity_ids: set[int],
) -> bool:
    """Fast bounded matching for the admin readiness overview."""
    blob = (article.search_text or f"{article.title or ''} {article.content or ''}").casefold()
    for item in watchlist:
        if (
            item.entity_id
            and item.item_type in {
                WatchlistItemType.ENTITY,
                WatchlistItemType.OPPONENT,
            }
            and item.entity_id in mentioned_entity_ids
        ):
            return True
        if (
            item.source_id
            and item.item_type == WatchlistItemType.SOURCE
            and item.source_id == article.source_id
        ):
            return True
        if item.item_type in {
            WatchlistItemType.KEYWORD,
            WatchlistItemType.TOPIC,
            WatchlistItemType.FACEBOOK_PAGE,
        }:
            # The whole value used to be tested as one literal string,
            # so an account whose value listed a party's three names
            # matched nothing and this overview called it "thin" and
            # told the operator to broaden the watchlist.
            if text_matches_terms(blob, watchlist_terms(item.value)):
                return True
    return False


@app.get("/api/v1/admin/ingestion/source-health")
def list_ingestion_source_health(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Return per-source stats for the latest ingestion run."""
    run = (
        db.query(IngestionRun)
        .filter(IngestionRun.country_code == country_code)
        .order_by(IngestionRun.started_at.desc())
        .first()
    )
    if not run:
        return {"run": None, "sources": [], "summary": {"recommendations": ["Run ingestion once to populate source health."]}}
    rows = (
        db.query(IngestionSourceStat)
        .filter(IngestionSourceStat.run_id == run.id)
        .order_by(IngestionSourceStat.source_name.asc())
        .all()
    )
    attention_statuses = {"error", "degraded", "no_links", "no_posts", "failing"}
    # Whether the operator has this source switched off. The stat row
    # records what the last crawl did; only the sources table knows
    # whether anyone still wants it crawled, and nothing joined the
    # two -- so a source deliberately disabled weeks ago produced the
    # queue's only P0, telling the operator to go and debug it.
    disabled_names = {
        name for (name,) in db.query(Source.name).filter(
            Source.country_code == country_code,
            Source.is_active == False,
        ).all()
    }

    def is_parked_social(row: IngestionSourceStat) -> bool:
        return (
            row.source_name == "Facebook Pages"
            and row.source_type == "social_media"
            and row.status == "no_posts"
            and not settings.facebook_access_token
        )

    attention_rows = [
        row
        for row in rows
        if not is_parked_social(row)
        and row.source_name not in disabled_names
        and (row.status in attention_statuses or row.error_count)
    ]
    stale_minutes = None
    if run.finished_at:
        stale_minutes = round((utc_now() - run.finished_at).total_seconds() / 60)
    recommendations = []
    if stale_minutes is not None and stale_minutes > settings.ingestion_interval_minutes * 2:
        recommendations.append(
            f"Last completed run is {stale_minutes} minutes old; scheduler may need attention."
        )
    for row in attention_rows[:5]:
        if row.status == "no_links":
            recommendations.append(f"{row.source_name}: scraper discovered no article links; check selectors.")
        elif row.status == "error":
            recommendations.append(f"{row.source_name}: ingestion errors reported; inspect source config.")
        elif row.status == "degraded":
            recommendations.append(f"{row.source_name}: scraper/RSS returned little usable content.")
        elif row.status == "no_posts":
            recommendations.append(f"{row.source_name}: no posts found in latest check.")
        elif row.error_count:
            recommendations.append(f"{row.source_name}: {row.error_count} failed items in latest run.")
    if not recommendations:
        recommendations.append("Latest ingestion run looks healthy.")
    return {
        "run": {
            "id": run.id,
            "status": run.status,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
            "total_sources": run.total_sources,
            "total_raw": run.total_raw,
            "total_new": run.total_new,
            "total_duplicate": run.total_duplicate,
            "total_duplicate_fuzzy": run.total_duplicate_fuzzy,
            "total_error": run.total_error,
        },
        "summary": {
            "latest_run_age_minutes": stale_minutes,
            "healthy_count": len([row for row in rows if row.status == "healthy"]),
            "caught_up_count": len([row for row in rows if _is_caught_up_source(row)]),
            "rss_only_count": len([row for row in rows if row.status == "rss_only"]),
            "parked_social_count": len([row for row in rows if is_parked_social(row)]),
            "disabled_count": len([row for row in rows if row.source_name in disabled_names]),
            "attention_count": len(attention_rows),
            "recommendations": recommendations[:6],
        },
        "sources": [
            {
                "id": row.id,
                "source_name": row.source_name,
                "source_url": row.source_url,
                "source_type": row.source_type,
                "scraper_enabled": row.scraper_enabled,
                "rss_enabled": row.rss_enabled,
                "discovered_urls": row.discovered_urls,
                "scraped_count": row.scraped_count,
                "rss_count": row.rss_count,
                "raw_count": row.raw_count,
                "checked_count": row.checked_count,
                "new_count": row.new_count,
                "duplicate_count": row.duplicate_count,
                "duplicate_fuzzy_count": row.duplicate_fuzzy_count,
                "duplicate_streak": row.duplicate_streak,
                "stopped_early": row.stopped_early,
                "error_count": row.error_count,
                "success_count": row.success_count,
                "failed_count": row.failed_count,
                "average_word_count": row.average_word_count,
                "status": row.status,
                # Whether anyone still wants this source crawled. The
                # health view showed only what the crawl did, so a
                # switched-off source looked like a broken one.
                "is_active": row.source_name not in disabled_names,
                # Decided once, here. Live-ops recomputed it from a
                # narrower status list and its own error test, and
                # the two counts landed side by side on the overview.
                "needs_attention": row in attention_rows,
                "error_sample": row.error_sample,
                "checked_at": row.checked_at,
            }
            for row in rows
        ],
    }


@app.get("/api/v1/admin/ingestion/source-reliability")
def list_ingestion_source_reliability(
    country_code: str = "mk",
    runs: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Roll up recent ingestion health into an operator-friendly source scorecard."""
    recent_runs = (
        db.query(IngestionRun)
        .filter(IngestionRun.country_code == country_code)
        .order_by(IngestionRun.started_at.desc())
        .limit(runs)
        .all()
    )
    if not recent_runs:
        return {
            "country_code": country_code,
            "run_count": 0,
            "sources": [],
            "summary": {
                "average_score": 0,
                "excellent_count": 0,
                "stable_count": 0,
                "watch_count": 0,
                "broken_count": 0,
                "recommendations": ["Run ingestion to build source reliability history."],
            },
        }

    run_ids = [run.id for run in recent_runs]
    stats = (
        db.query(IngestionSourceStat)
        .filter(IngestionSourceStat.run_id.in_(run_ids))
        .all()
    )
    source_meta = {
        source.name: source
        for source in db.query(Source).filter(Source.country_code == country_code).all()
    }
    grouped: dict[str, list[IngestionSourceStat]] = {}
    for row in stats:
        grouped.setdefault(row.source_name, []).append(row)

    rows = []
    for source_name, items in grouped.items():
        items = sorted(items, key=lambda item: item.checked_at or datetime.datetime.min, reverse=True)
        attempts = len(items)
        raw_total = sum(item.raw_count for item in items)
        new_total = sum(item.new_count for item in items)
        duplicate_total = sum(item.duplicate_count + item.duplicate_fuzzy_count for item in items)
        error_total = sum(item.error_count + item.failed_count for item in items)
        healthy_runs = sum(1 for item in items if item.status in SETTLED_SOURCE_STATUSES)
        # Anything that is not settled wants an operator. Listing the
        # bad statuses instead meant a status nobody had thought of --
        # `scraper_failing` was the next one -- counted as neither
        # healthy nor needing attention, and simply vanished.
        attention_runs = sum(
            1 for item in items
            if item.status not in SETTLED_SOURCE_STATUSES or item.error_count
        )
        stopped_early_runs = sum(1 for item in items if item.stopped_early)
        duplicate_rate = duplicate_total / max(1, raw_total)
        error_rate = error_total / max(1, raw_total + error_total)
        freshness = items[0].checked_at if items else None
        latest = items[0]

        score = 100
        score -= min(45, round(error_rate * 100))
        score -= attention_runs * 8
        score -= 12 if all(item.raw_count == 0 for item in items) else 0
        score += min(15, healthy_runs * 4)
        score += 5 if stopped_early_runs else 0
        score = max(0, min(100, score))
        if latest.status == "disabled":
            score = 0
            status = "disabled"
        elif latest.status in {"failing", "no_links", "error"} and raw_total == 0:
            status = "broken"
            score = min(score, 30)
        else:
            status = "excellent" if score >= 85 else "stable" if score >= 70 else "watch" if score >= 45 else "broken"

        recommendations = []
        if latest.status == "no_links":
            recommendations.append("Check scraper selectors; latest run discovered no article links.")
        if latest.status == "disabled":
            recommendations.append("Source is disabled in configuration; re-enable only when needed.")
        if latest.status == "failing":
            recommendations.append("Source produced no usable items; run scraper preflight and inspect RSS availability.")
        if latest.status == "error" or latest.error_count:
            recommendations.append("Inspect latest error sample and source availability.")
        if latest.status == "degraded":
            recommendations.append("Review extraction quality and minimum text length.")
        if duplicate_rate > 0.75 and new_total <= 2:
            recommendations.append("Duplicate rate is high; stop-on-duplicates is working, but source may be caught up.")
        if not recommendations:
            recommendations.append("Source looks reliable across recent runs.")

        meta = source_meta.get(source_name)
        rows.append({
            "source_name": source_name,
            "source_url": latest.source_url,
            "source_type": latest.source_type,
            "configured_reliability": meta.reliability_score if meta else None,
            "political_leaning": meta.political_leaning if meta else "unknown",
            "ownership": meta.ownership if meta else None,
            "score": score,
            "status": status,
            "attempts": attempts,
            "healthy_runs": healthy_runs,
            "attention_runs": attention_runs,
            "raw_total": raw_total,
            "new_total": new_total,
            "duplicate_total": duplicate_total,
            "duplicate_rate": round(duplicate_rate, 3),
            "error_total": error_total,
            "error_rate": round(error_rate, 3),
            "stopped_early_runs": stopped_early_runs,
            "latest_status": latest.status,
            "latest_checked_at": freshness,
            "latest_error_sample": latest.error_sample,
            "recommendations": recommendations[:3],
        })

    rows.sort(key=lambda row: (row["score"], row["new_total"]), reverse=True)
    average_score = round(sum(row["score"] for row in rows) / max(1, len(rows)))
    summary = {
        "average_score": average_score,
        "excellent_count": len([row for row in rows if row["status"] == "excellent"]),
        "stable_count": len([row for row in rows if row["status"] == "stable"]),
        "watch_count": len([row for row in rows if row["status"] == "watch"]),
        "broken_count": len([row for row in rows if row["status"] == "broken"]),
        "disabled_count": len([row for row in rows if row["status"] == "disabled"]),
        "recommendations": [
            f"{row['source_name']}: {row['recommendations'][0]}"
            for row in rows
            if row["status"] in {"watch", "broken"}
        ][:6] or ["Recent source reliability looks usable for demos and monitoring."],
    }
    return {
        "country_code": country_code,
        "run_count": len(recent_runs),
        "sources": rows,
        "summary": summary,
    }


@app.get("/api/v1/admin/ingestion/source-health/{source_name}")
def get_source_failure_drilldown(
    source_name: str,
    country_code: str = "mk",
    limit: int = Query(default=10, le=50),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Inspect recent ingestion stats/errors for one source."""
    source = (
        db.query(Source)
        .filter(Source.country_code == country_code, Source.name == source_name)
        .first()
    )
    rows = (
        db.query(IngestionSourceStat)
        .filter(IngestionSourceStat.source_name == source_name)
        .order_by(IngestionSourceStat.checked_at.desc())
        .limit(limit)
        .all()
    )
    latest = rows[0] if rows else None
    suggested_fix = "No recent stats; run ingestion to populate diagnostics."
    if latest:
        if latest.status == "no_links":
            suggested_fix = "Check scraper include/exclude patterns and article link selectors for this portal."
        elif latest.status == "error" or latest.error_count:
            suggested_fix = "Open the source URL and inspect the latest error sample; the site may block requests or selectors may be stale."
        elif latest.status == "degraded":
            suggested_fix = "Review article extraction quality and minimum word count; scraper may be collecting non-article pages."
        elif latest.duplicate_streak:
            suggested_fix = "Source appears caught up; duplicate stop logic is protecting the run."
        else:
            suggested_fix = "Recent source checks look usable."
    return {
        "source": _source_admin_response(source) if source else None,
        "suggested_fix": suggested_fix,
        "latest_error": latest.error_sample if latest else None,
        "recent_runs": [
            {
                "id": row.id,
                "run_id": row.run_id,
                "status": row.status,
                "checked_at": row.checked_at,
                "discovered_urls": row.discovered_urls,
                "scraped_count": row.scraped_count,
                "rss_count": row.rss_count,
                "raw_count": row.raw_count,
                "new_count": row.new_count,
                "duplicate_count": row.duplicate_count,
                "duplicate_fuzzy_count": row.duplicate_fuzzy_count,
                "duplicate_streak": row.duplicate_streak,
                "stopped_early": row.stopped_early,
                "error_count": row.error_count,
                "failed_count": row.failed_count,
                "average_word_count": row.average_word_count,
                "error_sample": row.error_sample,
            }
            for row in rows
        ],
    }


@app.patch("/api/v1/admin/sources/{source_id}")
def update_source_config(
    source_id: int,
    request: SourceUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Edit source metadata used by reliability, filtering, and dashboards."""
    source = db.get(Source, source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    for field in ("is_active", "reliability_score", "source_type", "political_leaning", "ownership", "language"):
        value = getattr(request, field)
        if value is not None:
            setattr(source, field, value)
    db.commit()
    db.refresh(source)
    yaml_result = None
    if request.persist_to_yaml:
        yaml_result = _persist_source_config_to_yaml(source, request)
    response = _source_admin_response(source)
    response["yaml_persistence"] = yaml_result
    return response


@app.get("/api/v1/admin/sources/config-validation")
def validate_source_config(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Validate country source YAML without running network fetches."""
    return _source_config_validation_report(country_code, db)


@app.post("/api/v1/admin/sources/sync-from-config")
def sync_sources_from_config(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Create/update DB source rows from country YAML without deleting DB-only sources."""
    country_config = _load_country_config(country_code)
    created = []
    updated = []
    unchanged = []
    for source_config in country_config.get("sources", []):
        result = _sync_source_config_to_db(source_config, country_code, db)
        if result["status"] == "created":
            created.append(result)
        elif result["status"] == "updated":
            updated.append(result)
        else:
            unchanged.append(result)
    db.commit()
    validation = _source_config_validation_report(country_code, db)
    return {
        "country_code": country_code,
        "created_count": len(created),
        "updated_count": len(updated),
        "unchanged_count": len(unchanged),
        "created": created,
        "updated": updated,
        "unchanged": unchanged[:20],
        "db_only_sources": validation.get("db_only_sources", []),
        "validation_summary": validation.get("summary", {}),
    }


@app.post("/api/v1/admin/sources/{source_id}/scraper-preflight")
def run_source_scraper_preflight(
    source_id: int,
    max_articles: int = Query(default=3, ge=1, le=10),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Run a focused scraper preflight for one configured source."""
    source = db.get(Source, source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    country_config = _load_country_config(source.country_code)
    source_config = _find_source_config(country_config, source.name)
    if not source_config:
        raise HTTPException(status_code=404, detail="Source not found in country YAML config")
    source_config = {**source_config, "country_code": source.country_code}
    return _scraper_preflight_result(source_config, max_articles=max_articles)


@app.post("/api/v1/admin/scrapers/preflight")
def run_scraper_preflight(
    country_code: str = "mk",
    max_sources: int = Query(default=6, ge=1, le=25),
    max_articles: int = Query(default=2, ge=1, le=5),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Run a bounded scraper preflight across enabled sources."""
    country_config = _load_country_config(country_code)
    rows = []
    for source_config in country_config.get("sources", [])[:max_sources]:
        rows.append(_scraper_preflight_result(
            {**source_config, "country_code": country_code},
            max_articles=max_articles,
        ))
    summary = {
        "healthy": len([row for row in rows if row["status"] == "healthy"]),
        "degraded": len([row for row in rows if row["status"] == "degraded"]),
        "failing": len([row for row in rows if row["status"] in {"failing", "no_links", "error"}]),
        "disabled": len([row for row in rows if row["status"] == "disabled"]),
    }
    return {"country_code": country_code, "summary": summary, "sources": rows}


@app.get("/api/v1/admin/launch-checklist")
def get_launch_checklist(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Pilot/demo readiness checklist from operational signals."""
    scheduler = get_scheduler_status(country_code=country_code, db=db, _=_)
    source_health = list_ingestion_source_health(country_code=country_code, db=db, _=_)
    source_config_validation = _source_config_validation_report(country_code, db)
    source_config_summary = source_config_validation.get("summary", {})
    config_path = settings.countries_dir / f"{_code_to_filename(country_code)}.yaml"
    config_backups = list(_config_backup_dir().glob(f"{config_path.stem}-*.yaml"))
    subscriptions = (
        db.query(Subscription)
        .filter(Subscription.country_code == country_code, Subscription.is_active == True)
        .count()
    )
    client_count = db.query(Client).filter(Client.country_code == country_code, Client.is_active == True).count()
    alert_count = db.query(Alert).filter(Alert.is_active == True).count()
    saved_brief_count = db.query(SavedBriefing).count()
    story_spread = list_story_spread(days=30, country_code=country_code, limit=12, db=db)
    story_summary = story_spread.get("summary", {})
    article_quality = audit_article_quality(country_code=country_code, limit=25, method="all", db=db, _=_)
    entity_quality = entity_quality_report(limit=500, db=db, _=_)
    checks = [
        {
            "key": "sources_healthy",
            "label": "Sources healthy",
            "status": "pass" if source_health.get("summary", {}).get("attention_count", 1) == 0 else "warn",
            "detail": f"{source_health.get('summary', {}).get('healthy_count', 0)} healthy, {source_health.get('summary', {}).get('attention_count', 0)} need attention.",
        },
        {
            "key": "scheduler_fresh",
            "label": "Scheduler fresh",
            "status": "pass" if not scheduler.get("stale_warning") and scheduler.get("heartbeat", {}).get("healthy") else "warn",
            "detail": (
                f"Scheduler status: {scheduler.get('status')}; last run {scheduler.get('stale_minutes')} minutes ago; "
                f"heartbeat {scheduler.get('heartbeat', {}).get('age_minutes')} minutes ago."
            ),
        },
        {
            "key": "source_config_persisted",
            "label": "Source config valid",
            "status": (
                "fail" if source_config_summary.get("critical_count", 0) else
                "pass" if config_path.exists() and source_config_summary.get("warning_count", 1) == 0 else
                "warn"
            ),
            "detail": (
                f"Country YAML exists at {config_path.name}; "
                f"{source_config_summary.get('critical_count', 0)} critical, "
                f"{source_config_summary.get('warning_count', 0)} warnings; "
                f"{len(config_backups)} config backups available."
                if config_path.exists() else "Country YAML file is missing."
            ),
        },
        {
            "key": "clients_ready",
            "label": "Clients configured",
            "status": "pass" if client_count >= 3 else "warn",
            "detail": f"{client_count} active clients configured.",
        },
        {
            "key": "alerts_ready",
            "label": "Alerts configured",
            "status": "pass" if alert_count >= 1 else "warn",
            "detail": f"{alert_count} active alert rules.",
        },
        {
            "key": "digest_ready",
            "label": "Daily digest ready",
            "status": "pass" if subscriptions >= 1 or saved_brief_count >= 1 else "warn",
            "detail": f"{subscriptions} active subscriptions, {saved_brief_count} saved briefings.",
        },
        {
            "key": "story_validation_ready",
            "label": "Story validation ready",
            "status": "pass" if story_summary.get("validated", 0) > 0 or story_summary.get("multi_source", 0) > 0 else "warn",
            "detail": (
                f"{story_summary.get('validated', 0)} validated, "
                f"{story_summary.get('multi_source', 0)} multi-source, "
                f"{story_summary.get('single_source', 0)} single-source story clusters in the last 30 days."
            ),
        },
        {
            "key": "article_quality_ready",
            "label": "Article quality clean",
            "status": "pass" if article_quality.get("issue_count", 0) == 0 else "warn",
            "detail": f"{article_quality.get('issue_count', 0)} stored article quality issues flagged.",
        },
        {
            "key": "entity_quality_ready",
            "label": "Entity quality clean",
            "status": "pass" if entity_quality.get("suspicious_count", 0) == 0 else "warn",
            "detail": f"{entity_quality.get('suspicious_count', 0)} suspicious unreviewed entities flagged.",
        },
        {
            "key": "smoke_test",
            "label": "Smoke test",
            "status": "manual",
            "detail": f"Run `{operator_command('smoke_test.py')}` before demos.",
        },
    ]
    # Every check above is about getting articles in and keeping them
    # clean. None of them was about whether the pipeline had read any
    # of them. On the corpus the three eval sets were scored against --
    # 100 of 1,578 articles processed -- this screen reported "Entity
    # quality clean: pass", "Story validation ready: pass" and "Daily
    # digest ready: pass", because each one is true of the six per cent
    # it could see. An operator would have fixed the scheduler and the
    # alerts and taken a client live on it.
    backlog = _processing_backlog(db, country_code)
    checks.append({
        "key": "corpus_processed",
        "label": "Corpus processed",
        "status": (
            "pass" if not backlog["pending"]
            else "fail" if backlog["processed_share"] < 0.5
            else "warn"
        ),
        "detail": (
            f"{backlog['processed']} of {backlog['stored']} stored article(s) "
            f"have been through the pipeline ({backlog['processed_share']:.0%}). "
            + (
                "Entity mentions, attack detection and the chat read only that "
                f"share; run `{operator_command('reprocess_entities.py --apply')}`."
                if backlog["pending"] else "Nothing is waiting."
            )
        ),
    })
    # An archive nobody filled. `office_summary` answers "what has this
    # person held" from entity_roles, and the chat's history mode asks
    # it on every question about a named figure; with no rows it says
    # nothing and says nothing about saying nothing.
    role_count = db.query(EntityRole).count()
    checks.append({
        "key": "offices_known",
        "label": "Offices on record",
        "status": "pass" if role_count else "warn",
        "detail": (
            f"{role_count} office(s) recorded against entities."
            if role_count else
            "No offices on record, so a history answer cannot say what "
            f"somebody held. Run `{operator_command('import_wikidata_roles.py')}` "
            f"or `{operator_command('ingest_assembly.py')}`."
        ),
    })
    # Who may speak. The gate on the response pack and the press brief
    # refuses per request, which an operator only discovers when a
    # client rings to say a button stopped working. This says it before
    # the demo instead of during it.
    client_rows = (
        db.query(Client)
        .filter(Client.is_active.is_(True), Client.country_code == country_code)
        .all()
    )
    verified = [row for row in client_rows if row.identity_verified_at is not None]
    unverified = [row.name for row in client_rows if row.identity_verified_at is None]
    checks.append({
        "key": "identities_verified",
        "label": "Accounts verified to speak",
        "status": (
            "pass" if client_rows and not unverified
            else "warn" if client_rows
            else "manual"
        ),
        "detail": (
            f"{len(verified)} of {len(client_rows)} active account(s) may generate "
            "a response draft or press brief in their own name"
            + (
                ". Waiting: " + ", ".join(sorted(unverified)[:5])
                + (f" and {len(unverified) - 5} more" if len(unverified) > 5 else "")
                + ". Monitoring works for all of them; record verification at "
                "POST /api/v1/admin/clients/{id}/identity-verification."
                if unverified else "."
            )
        ) if client_rows else "No active accounts for this country yet.",
    })
    # Whether the database the product is running on has the columns
    # the product reads. Nothing checked, and the owner's own database
    # had drifted eight revisions behind while looking current, missing
    # the audit log, the brief subscriber list, the TOTP columns and
    # the identity-verification columns -- four shipped features whose
    # tables and columns were simply not there.
    try:
        addable, by_hand = inspect_drift(db.get_bind())
    except Exception:  # a check that cannot run must not fail the page
        addable, by_hand = [], []
    checks.append({
        "key": "schema_matches_models",
        "label": "Database schema",
        "status": "pass" if not addable else "fail",
        "detail": (
            "The database has every table and column the product reads."
            if not addable else
            f"{len(addable)} table(s), column(s) or index(es) the product "
            f"reads are missing. Run `{operator_command('repair_schema.py')}` "
            "to see them, then again with --apply."
        ) + (
            f" {len(by_hand)} difference(s) need a person: "
            + "; ".join(described for _, described, _ in by_hand[:3])
            if by_hand else ""
        ),
    })
    # Which watchlist names the product recognises. A name matched as
    # a string still works -- that is how every one of them worked
    # before resolution existed -- but it misses the inflected and
    # capitalised forms the registry knows, and on the processed corpus
    # that was 21 of 116 articles for one figure.
    named_items = (
        db.query(ClientWatchlistItem)
        .join(Client, Client.id == ClientWatchlistItem.client_id)
        .filter(Client.country_code == country_code, Client.is_active.is_(True))
        .filter(ClientWatchlistItem.item_type.in_([
            WatchlistItemType.ENTITY, WatchlistItemType.OPPONENT,
        ]))
        .all()
    )
    text_only = [item for item in named_items if not item.entity_id]
    checks.append({
        "key": "watchlist_names_resolved",
        "label": "Watchlist names recognised",
        "status": (
            "pass" if named_items and not text_only
            else "warn" if named_items
            else "manual"
        ),
        "detail": (
            f"{len(named_items) - len(text_only)} of {len(named_items)} tracked "
            "name(s) are attached to a registry entity"
            + (
                f". {len(text_only)} still match as plain text; run "
                "POST /api/v1/admin/watchlist/resolve to see what a pass would "
                "attach."
                if text_only else "."
            )
        ) if named_items else "No people or organisations are being tracked yet.",
    })
    overall = "ready" if all(check["status"] in {"pass", "manual"} for check in checks) else "needs_attention"
    return {"country_code": country_code, "overall": overall, "checks": checks}


@app.get("/api/v1/admin/ops/fix-queue")
def get_operations_fix_queue(
    country_code: str = "mk",
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Prioritized daily operations queue across source, article, and entity quality."""
    # The whole backlog, so the badge says how much work there is
    # rather than how many rows this page asked for. Counted off the
    # truncated list, "25 queued" was the page size: an operator
    # clearing the queue watched the number stay where it was.
    items = _operations_fix_queue(
        country_code=country_code, limit=FIX_QUEUE_BACKLOG_CEILING, db=db, user=_,
    )
    summary = {
        "total": len(items),
        "p0": len([item for item in items if item["priority"] == "p0"]),
        "p1": len([item for item in items if item["priority"] == "p1"]),
        "p2": len([item for item in items if item["priority"] == "p2"]),
        # True when the total above is the ceiling rather than the
        # backlog, so the page can say "500+".
        "total_capped": len(items) >= FIX_QUEUE_BACKLOG_CEILING,
        "shown": min(len(items), limit),
        "by_area": {},
    }
    for item in items:
        summary["by_area"][item["area"]] = summary["by_area"].get(item["area"], 0) + 1
    return {
        "country_code": country_code,
        "generated_at": utc_now().isoformat(),
        "summary": summary,
        "items": items[:limit],
    }


@app.get("/api/v1/admin/article-quality")
def audit_article_quality(
    country_code: str = "mk",
    limit: int = Query(default=25, le=100),
    method: str = "scrape",
    include_reviewed: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Return likely non-article pages already stored in the database."""
    query = (
        db.query(Article)
        .join(Source, Source.id == Article.source_id)
        .filter(Source.country_code == country_code)
    )
    if not include_reviewed:
        query = query.filter(or_(
            Article.quality_status == None,
            Article.quality_status.notin_(["approved", "excluded"]),
        ))
    if method != "all":
        query = query.filter(Article.ingestion_method == method)
    # One more than the ceiling, so a full page tells us there was more
    # behind it without a second query.
    query = query.order_by(Article.ingested_at.desc()).limit(
        ARTICLE_QUALITY_SCAN_CEILING + 1
    )

    issues = []
    reason_counts = {}
    issue_count = 0
    scanned = 0
    # The scan used to stop at the page size, and `issue_count` was the
    # length of the page. An operator looking at "25 flagged" was
    # looking at the number 25: they approved one, the next flagged
    # article moved up into the page, and the count sat exactly where
    # it was. Count every issue in the scan; return a page of them.
    for article in query.all():
        scanned += 1
        if scanned > ARTICLE_QUALITY_SCAN_CEILING:
            break
        reasons = stored_article_quality_reasons(article)
        if not reasons:
            continue
        issue_count += 1
        for reason in reasons:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
        if len(issues) >= limit:
            continue
        issues.append({
            "article_id": article.id,
            "source_name": article.source.name if article.source else "Unknown",
            "title": article.title,
            "url": article.url,
            "published_at": article.published_at,
            "ingested_at": article.ingested_at,
            "ingestion_method": article.ingestion_method,
            "word_count": article.word_count,
            "quality_status": article.quality_status or "active",
            "quality_notes": article.quality_notes,
            "quality_reviewed_at": article.quality_reviewed_at,
            "reasons": reasons,
        })

    return {
        "country_code": country_code,
        "method": method,
        "issue_count": issue_count,
        # True when the scan ran out of room rather than out of
        # articles, so the page can say "600+" instead of "600".
        "issue_count_capped": scanned > ARTICLE_QUALITY_SCAN_CEILING,
        "reason_counts": reason_counts,
        "issues": issues,
        "cleanup_command": operator_command(
            "audit_article_quality.py",
            "--country", country_code, "--method", method, "--limit", str(limit),
            "--apply", "--exclude",
        ),
    }


@app.patch("/api/v1/admin/articles/{article_id}/quality", response_model=ArticleResponse)
def update_article_quality_review(
    article_id: int,
    request: ArticleQualityReviewUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Mark stored article quality without deleting evidence from the database."""
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    article.quality_status = request.quality_status
    article.quality_notes = request.quality_notes
    article.quality_reviewed_at = utc_now()
    if request.quality_status == "excluded":
        article.is_processed = True
        article.processing_error = "Excluded from intelligence by article quality review"
    db.commit()
    db.refresh(article)
    return article_to_response(article)


@app.post("/api/v1/admin/articles/bulk-exclude-quality")
def bulk_exclude_quality_articles(
    country_code: str = "mk",
    limit: int = Query(default=25, le=100),
    method: str = "all",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Reversibly exclude currently flagged article-quality issues from intelligence outputs."""
    audit = audit_article_quality(
        country_code=country_code,
        limit=limit,
        method=method,
        include_reviewed=False,
        db=db,
        _=_,
    )
    article_ids = [issue["article_id"] for issue in audit.get("issues", [])]
    if not article_ids:
        return {"checked": audit.get("issue_count", 0), "excluded": 0, "article_ids": []}

    now = utc_now()
    articles = db.query(Article).filter(Article.id.in_(article_ids)).all()
    for article in articles:
        reasons = stored_article_quality_reasons(article)
        article.quality_status = "excluded"
        article.quality_notes = f"Bulk excluded by article quality audit: {', '.join(reasons)}"
        article.quality_reviewed_at = now
        article.is_processed = True
        article.processing_error = "Excluded from intelligence by article quality review"
    db.commit()
    return {
        "checked": audit.get("issue_count", 0),
        "excluded": len(articles),
        "article_ids": article_ids,
    }


@app.get("/api/v1/admin/intelligence-qa")
def get_intelligence_qa(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """One-page operational QA summary for demo and pilot readiness."""
    scheduler = get_scheduler_status(country_code=country_code, db=db, _=_)
    source_health = list_ingestion_source_health(country_code=country_code, db=db, _=_)
    source_config_validation = _source_config_validation_report(country_code, db)
    story_spread = list_story_spread(days=30, country_code=country_code, limit=12, db=db)
    article_quality = audit_article_quality(country_code=country_code, limit=25, method="all", db=db, _=_)
    entity_quality = entity_quality_report(limit=500, db=db, _=_)
    attack_backlog = build_attack_review_backlog(
        attack_review_queue(
            country_code=country_code, days=30, status="all", limit=250, db=db, _=_,
        ).get("candidates", []),
        utc_now(),
    )
    search_quality = search_quality_report(country_code=country_code, db=db, _=_)

    story_summary = story_spread.get("summary", {})
    source_summary = source_health.get("summary", {})
    source_config_summary = source_config_validation.get("summary", {})
    checks = [
        {
            "key": "freshness",
            "label": "Data freshness",
            "status": "pass" if not scheduler.get("stale_warning") else "warn",
            "detail": f"Last run {scheduler.get('stale_minutes')} minutes ago; heartbeat {scheduler.get('heartbeat', {}).get('age_minutes')} minutes old.",
            "recommendation": "Start the scheduler or run one ingestion cycle before demoing latest coverage.",
        },
        {
            "key": "sources",
            "label": "Source operations",
            "status": "pass" if source_summary.get("attention_count", 1) == 0 else "warn",
            "detail": f"{source_summary.get('healthy_count', 0)} healthy, {source_summary.get('attention_count', 0)} need attention.",
            "recommendation": "Open ingestion failure drilldown and fix the highest-value failing sources first.",
        },
        {
            "key": "source_config",
            "label": "Source configuration",
            "status": (
                "fail" if source_config_summary.get("critical_count", 0) else
                "pass" if source_config_summary.get("warning_count", 1) == 0 else
                "warn"
            ),
            "detail": (
                f"{source_config_summary.get('healthy_count', 0)} healthy configs, "
                f"{source_config_summary.get('warning_count', 0)} warnings, "
                f"{source_config_summary.get('critical_count', 0)} critical."
            ),
            "recommendation": "Open Admin Config Validation and fix critical YAML/RSS/scraper setup issues before demos.",
        },
        {
            "key": "story_validation",
            "label": "Story validation",
            "status": "pass" if story_summary.get("validated", 0) > 0 or story_summary.get("multi_source", 0) > 0 else "warn",
            "detail": f"{story_summary.get('validated', 0)} validated and {story_summary.get('multi_source', 0)} multi-source stories in 30 days.",
            "recommendation": "Rebuild story clusters after ingesting fresh data.",
        },
        {
            "key": "article_quality",
            "label": "Article quality",
            "status": "pass" if article_quality.get("issue_count", 0) == 0 else "warn",
            "detail": f"{article_quality.get('issue_count', 0)} likely bad stored articles found.",
            "recommendation": "Review flagged URLs before using them in client-facing summaries.",
        },
        {
            "key": "entity_quality",
            "label": "Entity quality",
            "status": "pass" if entity_quality.get("suspicious_count", 0) == 0 else "warn",
            "detail": f"{entity_quality.get('suspicious_count', 0)} suspicious unreviewed entities found.",
            "recommendation": "Use auto-hide noise, then manually approve important people, parties, and institutions.",
        },
    ]
    checks.append({
        "key": "attack_review",
        "label": "Attack review",
        # Detection is generous by design, so an unreviewed row is a
        # machine guess a client is already being shown as an attack.
        "status": attack_backlog["status"],
        "detail": attack_backlog["headline"],
        "recommendation": (
            "Work the attack review queue, lowest confidence first; those are the "
            "detections most likely to be telling a client something untrue."
        ),
    })
    stale_rows = (
        search_quality.get("stale_article_search_text", 0)
        + search_quality.get("stale_entity_search_text", 0)
    )
    checks.append({
        "key": "search_index",
        "label": "Search index",
        "status": "pass" if search_quality.get("status") == "ready" else "warn",
        "detail": (
            f"{stale_rows} sampled row(s) were indexed by an older normalizer and "
            "will not match searches that now work."
            if stale_rows else
            f"Search index is {search_quality.get('status', 'unknown').replace('_', ' ')}."
        ),
        "recommendation": (
            "Run scripts/backfill_search_text.py --force; stale rows look indexed "
            "and simply stop matching."
        ),
    })

    score = 100 - sum(0 if item["status"] == "pass" else 15 for item in checks)
    score = max(0, score)
    recommendations = [
        item["recommendation"]
        for item in checks
        if item["status"] != "pass"
    ][:5]
    return {
        "country_code": country_code,
        "generated_at": utc_now().isoformat(),
        "score": score,
        "status": "demo_ready" if score >= 80 else "needs_attention",
        "checks": checks,
        "recommendations": recommendations,
        "signals": {
            "scheduler": {
                "status": scheduler.get("status"),
                "stale_minutes": scheduler.get("stale_minutes"),
                "heartbeat_age_minutes": scheduler.get("heartbeat", {}).get("age_minutes"),
            },
            "sources": source_summary,
            "source_config": source_config_summary,
            "story_spread": story_summary,
            "article_quality": {
                "issue_count": article_quality.get("issue_count", 0),
                "reason_counts": article_quality.get("reason_counts", {}),
            },
            "entity_quality": {
                "checked": entity_quality.get("checked", 0),
                "suspicious_count": entity_quality.get("suspicious_count", 0),
                "reason_counts": entity_quality.get("reason_counts", {}),
            },
        },
    }


@app.get("/api/v1/admin/attacks/review")
def attack_review_queue(
    country_code: str = "mk",
    days: int = Query(default=30, ge=1, le=365),
    status: str = Query(default="all", pattern="^(all|unreviewed|confirmed|rejected|corrected)$"),
    limit: int = Query(default=80, ge=1, le=250),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Build an operator queue from live target-specific attack detections."""
    since = utc_now() - datetime.timedelta(days=days)
    watchlist = (
        db.query(ClientWatchlistItem)
        .join(Client, Client.id == ClientWatchlistItem.client_id)
        .filter(
            Client.country_code == country_code,
            Client.is_active == True,
            ClientWatchlistItem.response_assist_enabled == True,
            ClientWatchlistItem.entity_id.isnot(None),
            ClientWatchlistItem.item_type.in_([
                WatchlistItemType.ENTITY,
                WatchlistItemType.OPPONENT,
            ]),
        )
        .order_by(ClientWatchlistItem.priority.asc(), ClientWatchlistItem.id.asc())
        .limit(40)
        .all()
    )
    review_map = {
        (review.watchlist_item_id, review.article_id): review
        for review in db.query(AttackReview).filter(
            AttackReview.watchlist_item_id.in_([item.id for item in watchlist] or [-1])
        ).all()
    }
    candidates = []
    for item in watchlist:
        rows = articles_for_watchlist_item(db, item, since)[:20]
        for article, _, _ in rows:
            raw_detail = _attack_detail_for_article(item, article)
            review = review_map.get((item.id, article.id))
            if not raw_detail.get("is_attack") and not review:
                continue
            if (
                not raw_detail.get("is_attack")
                and review is not None
                and review.original_detail
            ):
                # The row is here because somebody filed a review on
                # it, and re-reading the article now finds no attack.
                # Showing the live reading left the operator a card
                # saying "Unknown attacker" and "no exact allegation
                # was extracted", with Confirm and Not-an-attack
                # underneath it: a decision about nothing. What they
                # are reviewing is the detection that was stored.
                raw_detail = {**review.original_detail, **{
                    key: value for key, value in raw_detail.items()
                    if key in ("published_at", "reported_by", "source_type",
                               "reliability_score")
                }}
            detail = _apply_attack_review(raw_detail, review)
            review_status = detail.get("review_status", "unreviewed")
            if status != "all" and review_status != status:
                continue
            candidates.append({
                "review_id": review.id if review else None,
                "review_status": review_status,
                "review_notes": review.notes if review else None,
                "client_id": item.client_id,
                "client_name": item.client.name if item.client else "Unknown client",
                "watchlist_item_id": item.id,
                "watchlist_label": item.label,
                "article_id": article.id,
                "title": article.title,
                "url": article.url,
                "source_name": article.source.name if article.source else "Unknown",
                "published_at": detail.get("published_at"),
                "attacker": detail.get("attacker"),
                "target": detail.get("target"),
                "allegation": detail.get("allegation"),
                "quote": detail.get("quote"),
                "categories": detail.get("categories", []),
                "confidence": detail.get("confidence", 0),
                "confidence_label": detail.get("confidence_label", "low"),
                "extraction_basis": detail.get("extraction_basis", []),
            })
    status_rank = {"unreviewed": 0, "corrected": 1, "confirmed": 2, "rejected": 3}
    candidates.sort(
        key=lambda row: (
            status_rank.get(row["review_status"], 9),
            -(row.get("confidence") or 0),
            row.get("published_at") or "",
        )
    )
    counts = defaultdict(int)
    for row in candidates:
        counts[row["review_status"]] += 1
    return {
        "country_code": country_code,
        "period_days": days,
        "summary": {
            "total": len(candidates),
            "unreviewed": counts["unreviewed"],
            "confirmed": counts["confirmed"],
            "rejected": counts["rejected"],
            "corrected": counts["corrected"],
        },
        "candidates": candidates[:limit],
    }


@app.put("/api/v1/admin/attacks/review/{watchlist_item_id}/{article_id}")
def review_attack_detection(
    watchlist_item_id: int,
    article_id: int,
    request: AttackReviewUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    """Persist an audited decision and immediately apply it to client results."""
    item = db.get(ClientWatchlistItem, watchlist_item_id)
    article = db.get(Article, article_id)
    if not item or not article:
        raise HTTPException(status_code=404, detail="Watchlist item or article not found")
    raw_detail = _attack_detail_for_article(item, article)
    if request.status == "corrected" and not (
        request.corrected_attacker or request.corrected_allegation or request.corrected_categories
    ):
        raise HTTPException(status_code=400, detail="A corrected review requires at least one corrected field")
    review = db.query(AttackReview).filter(
        AttackReview.watchlist_item_id == watchlist_item_id,
        AttackReview.article_id == article_id,
    ).first()
    if not review:
        review = AttackReview(
            client_id=item.client_id,
            watchlist_item_id=watchlist_item_id,
            article_id=article_id,
            original_detail=raw_detail,
        )
        db.add(review)
    review.status = request.status
    review.original_detail = raw_detail
    review.corrected_attacker = request.corrected_attacker
    review.corrected_target = request.corrected_target
    review.corrected_allegation = request.corrected_allegation
    review.corrected_categories = request.corrected_categories
    review.notes = request.notes
    review.reviewer_user_id = user.id
    review.reviewed_at = utc_now()
    _invalidate_client_dashboard_cache(db, item.client_id)
    db.commit()
    db.refresh(review)
    return {
        "id": review.id,
        "status": review.status,
        "watchlist_item_id": review.watchlist_item_id,
        "article_id": review.article_id,
        "reviewed_at": review.reviewed_at,
        "detail": _apply_attack_review(raw_detail, review),
    }


@app.get("/api/v1/legal-documents", response_model=list[LegalDocumentResponse])
def list_legal_documents(
    q: str = "",
    country_code: str = "mk",
    legal_area: Optional[str] = None,
    source_status: Optional[str] = None,
    limit: int = Query(default=50, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Search the internal legal reference library."""
    query = db.query(LegalDocument).filter(LegalDocument.country_code == country_code)
    if legal_area:
        query = query.filter(LegalDocument.legal_area.ilike(f"%{legal_area}%"))
    if source_status:
        query = query.filter(LegalDocument.source_status == LegalSourceStatus(source_status))
    if q:
        pattern = f"%{q}%"
        query = query.filter(or_(
            LegalDocument.title.ilike(pattern),
            LegalDocument.legal_area.ilike(pattern),
            LegalDocument.summary.ilike(pattern),
            LegalDocument.reference_text.ilike(pattern),
            LegalDocument.article_refs.ilike(pattern),
        ))
    documents = (
        query.order_by(LegalDocument.confidence_score.desc(), LegalDocument.updated_at.desc())
        .limit(limit)
        .all()
    )
    return [legal_document_to_response(document) for document in documents]


@app.get("/api/v1/admin/legal/quality")
def legal_library_quality(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Summarize legal-reference readiness for cautious response assistance."""
    documents = (
        db.query(LegalDocument)
        .filter(LegalDocument.country_code == country_code)
        .order_by(LegalDocument.updated_at.desc())
        .all()
    )
    status_counts = {status.value: 0 for status in LegalSourceStatus}
    area_counts: dict[str, int] = {}
    for document in documents:
        status_counts[document.source_status.value] = status_counts.get(document.source_status.value, 0) + 1
        for area in re.split(r"[;,]", document.legal_area or ""):
            area = area.strip().lower()
            if area:
                area_counts[area] = area_counts.get(area, 0) + 1
    required_coverage = _legal_required_coverage(documents)
    missing_coverage = [item for item in required_coverage if item["status"] == "missing"]
    research_leads = [item for item in required_coverage if item["status"] == "research_lead"]

    official_count = status_counts.get(LegalSourceStatus.OFFICIAL.value, 0)
    lawyer_verified_count = status_counts.get(LegalSourceStatus.LAWYER_VERIFIED.value, 0)
    needs_review_count = status_counts.get(LegalSourceStatus.NEEDS_REVIEW.value, 0)
    outdated_count = status_counts.get(LegalSourceStatus.OUTDATED_POSSIBLE.value, 0)
    recommendations = []
    if not documents:
        recommendations.append("Add official or lawyer-reviewed Macedonian legal references before enabling legal-context claims.")
    if lawyer_verified_count == 0:
        recommendations.append("Mark at least core constitutional and defamation/media-law references as lawyer verified after counsel review.")
    if needs_review_count or outdated_count:
        recommendations.append("Review references marked needs review or outdated before citing them in response packs.")
    if official_count + lawyer_verified_count < 5:
        recommendations.append("Expand official references for constitution, criminal procedure, civil liability/defamation, elections, and media regulation.")
    if missing_coverage:
        labels = ", ".join(item["label"] for item in missing_coverage[:4])
        recommendations.append(f"Add legal research leads for uncovered areas: {labels}.")
    if research_leads:
        labels = ", ".join(item["label"] for item in research_leads[:4])
        recommendations.append(f"Verify exact official texts or counsel review for research-lead areas: {labels}.")
    # Which of those gaps is actually costing the product something.
    # Demand comes from detected allegation language, supply from the
    # coverage rows above, so the two cannot disagree about "covered".
    attack_categories: dict[str, int] = {}
    since = utc_now() - datetime.timedelta(days=LEGAL_DEMAND_WINDOW_DAYS)
    for article in (
        db.query(Article)
        .join(Source)
        .filter(Source.country_code == country_code, active_article_filter())
        .filter(Article.published_at >= since)
        .limit(500)
        .all()
    ):
        text_value = f"{article.title} {article.content or ''}".lower()
        for category in _attack_categories(text_value):
            attack_categories[category] = attack_categories.get(category, 0) + 1
    open_assignments = {
        row.legal_document_id
        for row in db.query(LegalReviewAssignment)
        .filter(LegalReviewAssignment.completed_at == None)
        .all()
    }
    assigned_keys = {
        item["key"]
        for item in required_coverage
        if any(
            reference_id in open_assignments
            for reference_id in (item.get("reference_ids") or [])
        )
    }
    counsel_priorities = build_legal_priorities(
        required_coverage,
        attack_categories,
        assigned_keys,
        LEGAL_DEMAND_WINDOW_DAYS,
    )
    if counsel_priorities["unbacked_in_use"]:
        recommendations.insert(0, counsel_priorities["headline"])

    if not recommendations:
        recommendations.append("Legal library is ready as a research aid; final legal positions still require counsel.")

    status = "ready"
    if not documents or official_count + lawyer_verified_count < 3 or missing_coverage:
        status = "thin"
    if needs_review_count or outdated_count or research_leads:
        status = "needs_review"

    return {
        "country_code": country_code,
        "status": status,
        "total": len(documents),
        "status_counts": status_counts,
        "official_or_verified": official_count + lawyer_verified_count,
        "lawyer_verified_count": lawyer_verified_count,
        "needs_review_count": needs_review_count,
        "outdated_count": outdated_count,
        "areas": [
            {"area": area, "count": count}
            for area, count in sorted(area_counts.items(), key=lambda item: (-item[1], item[0]))[:12]
        ],
        "required_coverage": required_coverage,
        "counsel_priorities": counsel_priorities,
        "coverage_summary": {
            "covered": len([item for item in required_coverage if item["status"] == "covered"]),
            "research_lead": len(research_leads),
            "missing": len(missing_coverage),
        },
        "recommendations": recommendations,
    }


def _legal_required_coverage(documents: list[LegalDocument]) -> list[dict]:
    coverage = []
    verified_statuses = {
        LegalSourceStatus.OFFICIAL.value,
        LegalSourceStatus.LAWYER_VERIFIED.value,
    }
    for requirement in REQUIRED_LEGAL_COVERAGE:
        matches = []
        for document in documents:
            haystack = " ".join([
                document.title or "",
                document.legal_area or "",
                document.summary or "",
                document.reference_text or "",
                document.article_refs or "",
                " ".join(document.tags or []),
            ]).lower()
            if any(keyword in haystack for keyword in requirement["keywords"]):
                matches.append(document)
        verified_count = len([
            document for document in matches
            if document.source_status.value in verified_statuses
        ])
        if verified_count:
            status = "covered"
        elif matches:
            status = "research_lead"
        else:
            status = "missing"
        coverage.append({
            "key": requirement["key"],
            "label": requirement["label"],
            "status": status,
            "total_references": len(matches),
            "official_or_verified": verified_count,
            "needs_review": len([
                document for document in matches
                if document.source_status in {
                    LegalSourceStatus.NEEDS_REVIEW,
                    LegalSourceStatus.OUTDATED_POSSIBLE,
                    LegalSourceStatus.UNOFFICIAL_COPY,
                }
            ]),
            # Every match, not just the three shown, so an open counsel
            # assignment on a lower-ranked reference is still visible.
            "reference_ids": [document.id for document in matches],
            "top_references": [
                {
                    "id": document.id,
                    "title": document.title,
                    "source_status": document.source_status.value,
                    "confidence_score": document.confidence_score,
                }
                for document in sorted(
                    matches,
                    key=lambda item: (item.source_status.value not in verified_statuses, -(item.confidence_score or 0)),
                )[:3]
            ],
        })
    return coverage


@app.post("/api/v1/legal-documents", response_model=LegalDocumentResponse)
def create_legal_document(
    request: LegalDocumentCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Add a manually reviewed legal reference to the internal library."""
    if request.source_status == LegalSourceStatus.LAWYER_VERIFIED.value:
        raise HTTPException(
            status_code=400,
            detail="Create the reference first, then use the audited legal review endpoint.",
        )
    document = LegalDocument(
        title=request.title,
        country_code=request.country_code,
        legal_area=request.legal_area,
        source_url=request.source_url,
        source_name=request.source_name,
        source_status=LegalSourceStatus(request.source_status),
        language=request.language,
        tags=request.tags,
        summary=request.summary,
        reference_text=request.reference_text,
        article_refs=request.article_refs,
        confidence_score=request.confidence_score,
        notes=request.notes,
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return legal_document_to_response(document)


@app.patch("/api/v1/legal-documents/{document_id}", response_model=LegalDocumentResponse)
def update_legal_document(
    document_id: int,
    request: LegalDocumentUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Update a legal reference after review or source verification."""
    document = db.get(LegalDocument, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Legal document not found")
    for field in (
        "title", "legal_area", "source_url", "source_name", "summary",
        "reference_text", "article_refs", "confidence_score", "notes",
    ):
        value = getattr(request, field)
        if value is not None:
            setattr(document, field, value)
    if request.source_status is not None:
        if request.source_status == LegalSourceStatus.LAWYER_VERIFIED.value:
            raise HTTPException(
                status_code=400,
                detail="Use the audited legal review endpoint for lawyer verification.",
            )
        document.source_status = LegalSourceStatus(request.source_status)
    if request.tags is not None:
        document.tags = request.tags
    if request.mark_verified:
        raise HTTPException(
            status_code=400,
            detail="Use the audited legal review endpoint for lawyer verification.",
        )
    db.commit()
    db.refresh(document)
    return legal_document_to_response(document)


LEGAL_REVIEW_DECISIONS = {
    "lawyer_verified": LegalSourceStatus.LAWYER_VERIFIED,
    "needs_review": LegalSourceStatus.NEEDS_REVIEW,
    "outdated_possible": LegalSourceStatus.OUTDATED_POSSIBLE,
    "unofficial_copy": LegalSourceStatus.UNOFFICIAL_COPY,
    "official_source_confirmed": LegalSourceStatus.OFFICIAL,
}


@app.get("/api/v1/admin/legal/review-queue")
def legal_review_queue(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Return references that still need counsel or source-status review."""
    documents = (
        db.query(LegalDocument)
        .filter(
            LegalDocument.country_code == country_code,
            LegalDocument.source_status != LegalSourceStatus.LAWYER_VERIFIED,
        )
        .order_by(LegalDocument.confidence_score.desc(), LegalDocument.updated_at.asc())
        .all()
    )
    document_ids = [document.id for document in documents]
    assignments = (
        db.query(LegalReviewAssignment)
        .filter(
            LegalReviewAssignment.legal_document_id.in_(document_ids),
            LegalReviewAssignment.status.in_(
                ["pending_qualification", "assigned", "in_review"]
            ),
        )
        .order_by(LegalReviewAssignment.created_at.desc())
        .all()
        if document_ids else []
    )
    assignment_by_document = {}
    for assignment in assignments:
        assignment_by_document.setdefault(assignment.legal_document_id, assignment)
    items = []
    for document in documents:
        item = jsonable_encoder(legal_document_to_response(document))
        assignment = assignment_by_document.get(document.id)
        item["counsel_assignment"] = (
            jsonable_encoder(_legal_assignment_to_response(assignment))
            if assignment else None
        )
        items.append(item)
    return {
        "country_code": country_code,
        "count": len(documents),
        "assigned_count": len(assignment_by_document),
        "unassigned_count": len(documents) - len(assignment_by_document),
        "items": items,
    }


@app.get(
    "/api/v1/admin/legal/{document_id}/reviews",
    response_model=list[LegalReviewResponse],
)
def legal_review_history(
    document_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Return the immutable decision trail for one legal reference."""
    _legal_document_or_404(db, document_id)
    reviews = (
        db.query(LegalReview)
        .filter(LegalReview.legal_document_id == document_id)
        .order_by(LegalReview.reviewed_at.desc(), LegalReview.id.desc())
        .all()
    )
    return [legal_review_to_response(review) for review in reviews]


@app.get(
    "/api/v1/admin/legal/{document_id}/assignments",
    response_model=list[LegalReviewAssignmentResponse],
)
def legal_review_assignments(
    document_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Return counsel assignments without treating assignment as verification."""
    _legal_document_or_404(db, document_id)
    rows = (
        db.query(LegalReviewAssignment)
        .filter(LegalReviewAssignment.legal_document_id == document_id)
        .order_by(LegalReviewAssignment.created_at.desc())
        .all()
    )
    return [_legal_assignment_to_response(row) for row in rows]


@app.post(
    "/api/v1/admin/legal/{document_id}/assignments",
    response_model=LegalReviewAssignmentResponse,
)
def assign_legal_review(
    document_id: int,
    request: LegalReviewAssignmentCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    """Assign a reference to counsel while its safe-use status stays unchanged."""
    _legal_document_or_404(db, document_id)
    jurisdiction = (request.reviewer_jurisdiction or "").strip() or None
    qualification_reference = (
        request.qualification_reference or ""
    ).strip() or None
    assignment = LegalReviewAssignment(
        legal_document_id=document_id,
        assigned_by_user_id=user.id,
        reviewer_name=request.reviewer_name.strip(),
        reviewer_email=(request.reviewer_email or "").strip() or None,
        reviewer_organization=(request.reviewer_organization or "").strip() or None,
        reviewer_jurisdiction=jurisdiction,
        qualification_reference=qualification_reference,
        status="assigned" if jurisdiction and qualification_reference
        else "pending_qualification",
        scope=request.scope.strip(),
        due_at=request.due_at,
        notes=(request.notes or "").strip() or None,
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return _legal_assignment_to_response(assignment)


@app.post(
    "/api/v1/admin/legal/{document_id}/reviews",
    response_model=LegalReviewResponse,
)
def review_legal_document(
    document_id: int,
    request: LegalReviewCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    """Record an audited legal-reference decision and update its safe-use status."""
    if request.decision not in LEGAL_REVIEW_DECISIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported decision. Use one of: {', '.join(LEGAL_REVIEW_DECISIONS)}",
        )
    document = _legal_document_or_404(db, document_id)
    before = document.source_status.value
    next_status = LEGAL_REVIEW_DECISIONS[request.decision]
    assignment = (
        db.query(LegalReviewAssignment)
        .filter(
            LegalReviewAssignment.legal_document_id == document.id,
            LegalReviewAssignment.status.in_(
                ["pending_qualification", "assigned", "in_review"]
            ),
        )
        .order_by(LegalReviewAssignment.created_at.desc())
        .first()
    )
    if next_status == LegalSourceStatus.LAWYER_VERIFIED:
        if not _qualified_assignment_matches(
            assignment, request.reviewer_name
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Lawyer verification requires a matching counsel assignment "
                    "with jurisdiction and a qualification reference."
                ),
            )

    document.source_status = next_status
    if next_status == LegalSourceStatus.LAWYER_VERIFIED:
        verified_at = utc_now()
        document.verified_at = verified_at
        document.confidence_score = max(document.confidence_score or 0, 0.9)
        assignment.qualification_verified_at = verified_at
    else:
        document.verified_at = None

    review = LegalReview(
        legal_document_id=document.id,
        reviewer_user_id=user.id,
        reviewer_name=request.reviewer_name.strip(),
        reviewer_organization=(request.reviewer_organization or "").strip() or None,
        decision=request.decision,
        status_before=before,
        status_after=next_status.value,
        notes=request.notes.strip(),
        reviewed_at=utc_now(),
    )
    if assignment:
        assignment.status = "completed"
        assignment.completed_at = utc_now()
    db.add(review)
    db.commit()
    db.refresh(review)
    return legal_review_to_response(review)


def _legal_document_or_404(db: Session, document_id: int) -> LegalDocument:
    document = db.get(LegalDocument, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Legal document not found")
    return document


def legal_review_to_response(review: LegalReview) -> LegalReviewResponse:
    return LegalReviewResponse(
        id=review.id,
        legal_document_id=review.legal_document_id,
        reviewer_user_id=review.reviewer_user_id,
        reviewer_name=review.reviewer_name,
        reviewer_organization=review.reviewer_organization,
        decision=review.decision,
        status_before=review.status_before,
        status_after=review.status_after,
        notes=review.notes,
        reviewed_at=review.reviewed_at,
        created_at=review.created_at,
    )


def _legal_assignment_to_response(
    assignment: LegalReviewAssignment,
) -> LegalReviewAssignmentResponse:
    return LegalReviewAssignmentResponse(
        id=assignment.id,
        legal_document_id=assignment.legal_document_id,
        assigned_by_user_id=assignment.assigned_by_user_id,
        reviewer_name=assignment.reviewer_name,
        reviewer_email=assignment.reviewer_email,
        reviewer_organization=assignment.reviewer_organization,
        reviewer_jurisdiction=assignment.reviewer_jurisdiction,
        qualification_reference=assignment.qualification_reference,
        qualification_verified_at=assignment.qualification_verified_at,
        status=assignment.status,
        scope=assignment.scope,
        due_at=assignment.due_at,
        completed_at=assignment.completed_at,
        notes=assignment.notes,
        created_at=assignment.created_at,
        updated_at=assignment.updated_at,
    )


def _qualified_assignment_matches(
    assignment: Optional[LegalReviewAssignment],
    reviewer_name: str,
) -> bool:
    """Require a traceable qualification record for lawyer-verified status."""
    return bool(
        assignment
        and assignment.reviewer_name.strip().casefold()
        == reviewer_name.strip().casefold()
        and (assignment.reviewer_jurisdiction or "").strip()
        and (assignment.qualification_reference or "").strip()
    )


@app.get("/api/v1/timeline/daily")
def get_daily_timeline(
    days: int = Query(default=30, le=365),
    date_basis: str = Query(default="published", pattern="^(published|fetched|ingested)$"),
    country_code: Optional[str] = None,
    category: Optional[str] = None,
    entity_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Daily article counts by published, fetched, or ingested date."""
    since = utc_now() - datetime.timedelta(days=days)
    date_columns = {
        "published": func.coalesce(
            Article.published_at, Article.fetched_at, Article.ingested_at
        ),
        "fetched": Article.fetched_at,
        "ingested": Article.ingested_at,
    }
    date_column = date_columns[date_basis]
    day = func.date(date_column).label("day")

    query = (
        db.query(
            day,
            func.count(func.distinct(Article.id)).label("article_count"),
            func.count(func.distinct(Source.id)).label("source_count"),
        )
        .join(Source, Source.id == Article.source_id)
        .filter(date_column >= since)
    )

    if country_code:
        query = query.filter(Source.country_code == country_code)
    if category:
        query = query.join(ArticleCategoryModel).filter(
            ArticleCategoryModel.category == category
        )
    if entity_id:
        query = query.join(EntityMention).filter(
            EntityMention.entity_id == entity_id
        )

    rows = query.group_by(day).order_by(day).all()

    return [
        {
            "date": row.day,
            "article_count": row.article_count,
            "source_count": row.source_count,
            "date_basis": date_basis,
        }
        for row in rows
    ]


@app.get("/api/v1/sources/stats")
def get_source_stats(
    days: int = Query(default=90, le=365),
    country_code: Optional[str] = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Get source coverage, processing, and recency metrics."""
    since = utc_now() - datetime.timedelta(days=days)

    query = (
        db.query(
            Source.id,
            Source.name,
            Source.url,
            Source.country_code,
            Source.language,
            Source.reliability_score,
            Source.source_type,
            Source.political_leaning,
            Source.ownership,
            Source.is_active,
            func.count(Article.id).label("article_count"),
            func.max(Article.published_at).label("latest_article_at"),
            func.sum(
                case((Article.is_processed == True, 1), else_=0)
            ).label("processed_count"),
        )
        .outerjoin(
            Article,
            (Article.source_id == Source.id)
            & (
                (Article.published_at >= since)
                | (Article.published_at.is_(None))
            ),
        )
    )

    if country_code:
        query = query.filter(Source.country_code == country_code)

    rows = (
        query.group_by(
            Source.id,
            Source.name,
            Source.url,
            Source.country_code,
            Source.language,
            Source.reliability_score,
            Source.source_type,
            Source.political_leaning,
            Source.ownership,
            Source.is_active,
        )
        .order_by(desc("article_count"), Source.name)
        .all()
    )
    config_cache: dict[str, dict] = {}

    output = []
    for row in rows:
        if row.country_code not in config_cache:
            try:
                config_cache[row.country_code] = _load_country_config(row.country_code)
            except HTTPException:
                config_cache[row.country_code] = {"sources": []}
        yaml_config = _find_source_config(config_cache[row.country_code], row.name)
        output.append({
            "source_id": row.id,
            "name": row.name,
            "url": row.url,
            "country_code": row.country_code,
            "language": row.language,
            "reliability_score": row.reliability_score,
            "source_type": row.source_type,
            "political_leaning": row.political_leaning,
            "ownership": row.ownership,
            "is_active": row.is_active,
            "article_count": row.article_count,
            "processed_count": row.processed_count or 0,
            "latest_article_at": (
                row.latest_article_at.isoformat()
                if row.latest_article_at else None
            ),
            **_source_yaml_operational(yaml_config),
        })
    return output


@app.post("/api/v1/reports/generate", response_model=ReportResponse)
def generate_report(
    request: ReportRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Generate a news briefing report."""
    config = ReportConfig(
        country_code=request.country_code,
        date_from=request.date_from,
        date_to=request.date_to,
        categories=request.categories,
    )

    generator = PDFReportGenerator(db, settings.reports_dir)
    filepath = generator.generate(config)

    # Save report record
    report = Report(
        title=f"Briefing — {config.country_name}",
        country_code=config.country_code,
        format=ReportFormat.PDF,
        categories_filter={"categories": config.categories},
        date_from=config.date_from,
        date_to=config.date_to,
        file_path=str(filepath),
    )
    db.add(report)
    db.commit()

    return ReportResponse(
        report_id=report.id,
        file_path=str(filepath),
        article_count=0,
        categories=config.categories or [],
        date_range=(
            f"{config.date_from.strftime('%Y-%m-%d')} to "
            f"{config.date_to.strftime('%Y-%m-%d')}"
        ),
    )


@app.get("/api/v1/reports/{report_id}/download")
def download_report(
    report_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Download a generated report PDF."""
    report = db.get(Report, report_id)
    if not report or not report.file_path:
        raise HTTPException(status_code=404, detail="Report not found")
    _authorize_report_access(user, report)

    filepath = Path(report.file_path)
    if not filepath.exists():
        raise HTTPException(status_code=404, detail="Report file missing")

    return FileResponse(
        path=str(filepath),
        filename=filepath.name,
        media_type="application/pdf",
    )


# ── Routes: Subscriptions ────────────────────────────────────────────

@app.get("/api/v1/reports", response_model=list[ReportListItem])
def list_reports(
    limit: int = Query(default=20, le=100),
    client_id: Optional[int] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List generated PDF/report exports."""
    reports = (
        db.query(Report)
        .order_by(Report.created_at.desc())
        .limit(limit * 3)
        .all()
    )
    if user.role == UserRole.CLIENT:
        client_id = user.client_id
    if client_id:
        reports = [
            report for report in reports
            if _report_client_id(report) == client_id
        ]
    elif user.role not in (UserRole.ADMIN, UserRole.ANALYST):
        reports = []
    return [_report_list_item(report) for report in reports[:limit]]


@app.get("/api/v1/clients/{client_id}/saved-briefings",
         response_model=list[SavedBriefingResponse])
def list_saved_briefings(
    client_id: int,
    briefing_type: Optional[str] = None,
    status: Optional[str] = Query(default="active"),
    folder: Optional[str] = None,
    q: Optional[str] = None,
    tags: Optional[str] = None,
    limit: int = Query(default=30, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List structured saved work products for a client."""
    _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    query = db.query(SavedBriefing).filter(SavedBriefing.client_id == client_id)
    if briefing_type:
        query = query.filter(SavedBriefing.briefing_type == briefing_type)
    if status == "active":
        query = query.filter(SavedBriefing.status.in_(["active", "pinned"]))
    elif status and status != "all":
        query = query.filter(SavedBriefing.status == status)
    if folder:
        query = query.filter(SavedBriefing.folder == folder)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(or_(SavedBriefing.title.ilike(pattern), SavedBriefing.topic.ilike(pattern)))
    tag_values = [item.strip().lower() for item in (tags or "").split(",") if item.strip()]
    fetch_limit = min(max(limit * 3, limit), 300) if tag_values else limit
    briefings = query.order_by(SavedBriefing.updated_at.desc()).limit(fetch_limit).all()
    if tag_values:
        briefings = [
            briefing for briefing in briefings
            if set(tag_values).issubset({tag.lower() for tag in _saved_briefing_tags(briefing.tags)})
        ]
    return [saved_briefing_to_response(briefing) for briefing in briefings[:limit]]


@app.post("/api/v1/clients/{client_id}/saved-briefings",
          response_model=SavedBriefingResponse)
def create_saved_briefing(
    client_id: int,
    request: SavedBriefingCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Save a structured briefing payload for later reopening."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    if request.watchlist_item_id:
        item = (
            db.query(ClientWatchlistItem)
            .filter(
                ClientWatchlistItem.id == request.watchlist_item_id,
                ClientWatchlistItem.client_id == client_id,
            )
            .first()
        )
        if not item:
            raise HTTPException(status_code=404, detail="Watchlist item not found for client")
    if request.report_id and not db.get(Report, request.report_id):
        raise HTTPException(status_code=404, detail="Report not found")

    briefing = SavedBriefing(
        client_id=client_id,
        briefing_type=request.briefing_type,
        title=request.title,
        country_code=request.country_code or client.country_code,
        topic=request.topic,
        entity_id=request.entity_id,
        watchlist_item_id=request.watchlist_item_id,
        report_id=request.report_id,
        status=request.status or "active",
        folder=request.folder or "briefings",
        tags=request.tags,
        notes=request.notes,
        payload=jsonable_encoder(request.payload),
        source_article_ids=request.source_article_ids,
        confidence=request.confidence,
        created_by_user_id=user.id,
    )
    db.add(briefing)
    db.commit()
    db.refresh(briefing)
    return saved_briefing_to_response(briefing)


@app.get("/api/v1/clients/{client_id}/saved-briefings/{briefing_id}",
         response_model=SavedBriefingResponse)
def get_saved_briefing(
    client_id: int,
    briefing_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Open a saved structured briefing."""
    _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    briefing = (
        db.query(SavedBriefing)
        .filter(SavedBriefing.id == briefing_id, SavedBriefing.client_id == client_id)
        .first()
    )
    if not briefing:
        raise HTTPException(status_code=404, detail="Saved briefing not found")
    return saved_briefing_to_response(briefing)


@app.patch("/api/v1/clients/{client_id}/saved-briefings/{briefing_id}",
           response_model=SavedBriefingResponse)
def update_saved_briefing(
    client_id: int,
    briefing_id: int,
    request: SavedBriefingUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Edit saved prep-pack metadata or payload so briefings can be reused."""
    _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    briefing = (
        db.query(SavedBriefing)
        .filter(SavedBriefing.id == briefing_id, SavedBriefing.client_id == client_id)
        .first()
    )
    if not briefing:
        raise HTTPException(status_code=404, detail="Saved briefing not found")
    fields_set = request.model_fields_set if hasattr(request, "model_fields_set") else request.__fields_set__
    for field in (
        "briefing_type", "title", "country_code", "topic", "entity_id",
        "watchlist_item_id", "report_id", "status", "folder", "tags", "notes",
        "payload", "source_article_ids", "confidence",
    ):
        if field in fields_set:
            setattr(briefing, field, jsonable_encoder(getattr(request, field)))
    db.commit()
    db.refresh(briefing)
    return saved_briefing_to_response(briefing)


@app.post("/api/v1/clients/{client_id}/saved-briefings/{briefing_id}/duplicate",
          response_model=SavedBriefingResponse)
def duplicate_saved_briefing(
    client_id: int,
    briefing_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Duplicate a saved briefing as a reusable press-prep template."""
    _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    briefing = (
        db.query(SavedBriefing)
        .filter(SavedBriefing.id == briefing_id, SavedBriefing.client_id == client_id)
        .first()
    )
    if not briefing:
        raise HTTPException(status_code=404, detail="Saved briefing not found")
    copy = SavedBriefing(
        client_id=client_id,
        briefing_type=briefing.briefing_type,
        title=f"Copy - {briefing.title}",
        country_code=briefing.country_code,
        topic=briefing.topic,
        entity_id=briefing.entity_id,
        watchlist_item_id=briefing.watchlist_item_id,
        report_id=briefing.report_id,
        status="active",
        folder=briefing.folder or "briefings",
        tags=_saved_briefing_tags(briefing.tags),
        notes=briefing.notes,
        payload=jsonable_encoder(briefing.payload or {}),
        source_article_ids=list(briefing.source_article_ids or []),
        confidence=jsonable_encoder(briefing.confidence or {}),
        created_by_user_id=user.id,
    )
    db.add(copy)
    db.commit()
    db.refresh(copy)
    return saved_briefing_to_response(copy)


@app.post("/api/v1/clients/{client_id}/saved-briefings/{briefing_id}/report",
          response_model=ReportResponse)
def generate_saved_briefing_report(
    client_id: int,
    briefing_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generate a PDF from a saved briefing payload."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    _enforce_plan_feature(db, client, "pdf_reports")
    briefing = (
        db.query(SavedBriefing)
        .filter(SavedBriefing.id == briefing_id, SavedBriefing.client_id == client_id)
        .first()
    )
    if not briefing:
        raise HTTPException(status_code=404, detail="Saved briefing not found")

    payload = dict(briefing.payload or {})
    generator = BriefingExportGenerator(settings.reports_dir)
    if briefing.briefing_type == "party_briefing":
        filepath = generator.generate_party_briefing(client, payload)
    elif briefing.briefing_type == "response_pack":
        filepath = generator.generate_response_pack(client, payload)
    elif briefing.briefing_type in {"client_daily_brief", "topic_briefing"}:
        if briefing.briefing_type == "topic_briefing":
            payload = {
                "period_days": payload.get("period_days", 30),
                "headline": payload.get("headline") or briefing.title,
                "summary": payload.get("summary") or payload.get("coverage_summary"),
                "evidence_brief": payload.get("evidence_brief") or [],
                "recommended_actions": payload.get("recommended_actions") or payload.get("claims_to_verify") or [],
                "risk_items": payload.get("risk_items") or [],
                "matched_articles": payload.get("matched_articles") or payload.get("recent_articles") or [],
            }
        filepath = generator.generate_client_daily_brief(client, payload)
    elif briefing.briefing_type == "entity_briefing":
        filepath = generator.generate_entity_briefing(payload)
    else:
        summary_parts = [
            str(payload.get("summary") or payload.get("coverage_summary") or payload.get("description") or ""),
            str(briefing.notes or ""),
        ]
        generic_payload = {
            "period_days": payload.get("period_days", 30),
            "headline": briefing.title,
            "summary": "\n".join(part for part in summary_parts if part).strip()
            or "Saved prep pack exported from the client workspace.",
            "evidence_brief": payload.get("evidence_brief") or [],
            "recommended_actions": (
                payload.get("recommended_actions")
                or payload.get("suggested_talking_points")
                or payload.get("claims_to_verify")
                or payload.get("press_conference_outline")
                or []
            ),
            "risk_items": payload.get("risk_items") or [],
            "matched_articles": payload.get("matched_articles") or payload.get("source_articles") or [],
        }
        filepath = generator.generate_client_daily_brief(client, generic_payload)

    now = utc_now()
    report = Report(
        title=f"Saved Briefing - {briefing.title}",
        country_code=briefing.country_code or client.country_code,
        format=ReportFormat.PDF,
        categories_filter={
            "type": "saved_briefing",
            "client_id": client_id,
            "briefing_id": briefing.id,
            "briefing_type": briefing.briefing_type,
        },
        date_from=briefing.created_at or now,
        date_to=now,
        file_path=str(filepath),
        article_count=len(briefing.source_article_ids or []),
    )
    db.add(report)
    db.flush()
    briefing.report_id = report.id
    db.commit()
    db.refresh(report)
    db.refresh(briefing)
    return ReportResponse(
        report_id=report.id,
        file_path=str(filepath),
        article_count=report.article_count,
        categories=["saved_briefing", briefing.briefing_type],
        date_range=f"{report.date_from.strftime('%Y-%m-%d')} to {report.date_to.strftime('%Y-%m-%d')}",
    )


@app.get("/api/v1/subscriptions", response_model=list[SubscriptionResponse])
def list_subscriptions(
    country_code: Optional[str] = None,
    active_only: bool = False,
    limit: int = Query(default=100, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """List report/digest subscriptions for admin delivery control."""
    query = db.query(Subscription).order_by(Subscription.created_at.desc())
    if country_code:
        query = query.filter(Subscription.country_code == country_code)
    if active_only:
        query = query.filter(Subscription.is_active == True)
    subscriptions = query.limit(limit).all()
    return [
        SubscriptionResponse(
            id=subscription.id,
            email=subscription.email,
            name=subscription.name,
            country_code=subscription.country_code,
            categories=subscription.categories,
            frequency=subscription.frequency.value,
            format=subscription.format.value,
            is_active=subscription.is_active,
            last_sent_at=subscription.last_sent_at,
        )
        for subscription in subscriptions
    ]


@app.post("/api/v1/subscriptions", response_model=SubscriptionResponse)
def create_subscription(
    sub: SubscriptionCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Create a new report subscription."""
    subscription = Subscription(
        email=sub.email,
        name=sub.name,
        country_code=sub.country_code,
        categories=sub.categories,
        frequency=SubscriptionFrequency(sub.frequency),
        format=ReportFormat(sub.format),
    )
    db.add(subscription)
    db.commit()

    return SubscriptionResponse(
        id=subscription.id,
        email=subscription.email,
        name=subscription.name,
        country_code=subscription.country_code,
        categories=subscription.categories,
        frequency=subscription.frequency.value,
        format=subscription.format.value,
        is_active=subscription.is_active,
        last_sent_at=subscription.last_sent_at,
    )


@app.delete("/api/v1/subscriptions/{sub_id}")
def cancel_subscription(
    sub_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Cancel a subscription."""
    sub = db.get(Subscription, sub_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription not found")
    sub.is_active = False
    db.commit()
    return {"status": "cancelled"}


# ── Routes: Ingestion / Processing ───────────────────────────────────

@app.post("/api/v1/ingest/{country_code}", response_model=IngestResponse)
def trigger_ingestion(
    country_code: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Manually trigger article ingestion for a country and record source health."""
    # Load country config
    config_path = settings.countries_dir / f"{_code_to_filename(country_code)}.yaml"
    if not config_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"Country config not found: {country_code}",
        )

    with open(config_path, encoding="utf-8") as f:
        country_config = yaml.safe_load(f)

    run = IngestionRun(
        country_code=country_code,
        run_type="manual_ingest",
        status="running",
        total_sources=len(country_config.get("sources", [])),
    )
    db.add(run)
    db.commit()

    fetcher = RSSFetcher(
        delay_seconds=settings.scrape_delay_seconds,
        max_articles=settings.max_articles_per_feed,
    )
    scraper = ArticleScraper(
        delay_seconds=settings.scrape_delay_seconds,
        max_articles_per_source=settings.max_articles_per_feed,
    )
    facebook = FacebookPageFetcher(
        access_token=settings.facebook_access_token,
        api_version=settings.facebook_api_version,
        delay_seconds=settings.scrape_delay_seconds,
        max_posts_per_page=settings.max_facebook_posts_per_page,
    )

    pipeline = ProcessingPipeline(
        session=db,
        enable_ai=settings.enable_ai_summaries,
        api_key=settings.anthropic_api_key,
        model_path=settings.models_dir,
        languages=country_config.get("languages", ["en"]),
    )
    totals = {
        "total": 0,
        "checked": 0,
        "new": 0,
        "duplicate": 0,
        "duplicate_fuzzy": 0,
        "error": 0,
        "stopped_sources": 0,
    }

    try:
        for source in country_config.get("sources", []):
            source = {**source, "country_code": country_config.get("code", country_code)}
            if source.get("is_active", True) is False:
                _record_ingestion_source_stat(
                    db=db,
                    run=run,
                    source=source,
                    discovered_urls=0,
                    scraped_count=0,
                    rss_count=0,
                    stats={"total": 0, "checked": 0, "new": 0, "duplicate": 0, "duplicate_fuzzy": 0, "error": 0},
                    status="disabled",
                    raw_articles=[],
                )
                continue
            scraper_enabled = bool((source.get("scraper") or {}).get("enabled"))
            discovered_urls = scraper.discover_article_urls(source) if scraper_enabled else []
            discovered = len(discovered_urls)
            scraped_articles = scraper.scrape_source(source, article_urls=discovered_urls)
            rss_articles = fetcher.fetch_all_feeds(source) if source.get("rss_enabled", True) else []
            raw_articles = [*scraped_articles, *rss_articles]
            source_stats = pipeline.ingest_articles(
                raw_articles,
                stop_after_consecutive_duplicates=settings.stop_after_consecutive_duplicates,
            )
            _add_ingestion_totals(totals, source_stats)
            _record_ingestion_source_stat(
                db=db,
                run=run,
                source=source,
                discovered_urls=discovered,
                scraped_count=len(scraped_articles),
                rss_count=len(rss_articles),
                stats=source_stats,
                status=_ingestion_source_status(discovered, len(scraped_articles), source_stats),
                raw_articles=raw_articles,
            )

        _merge_facebook_monitors(country_config, db, country_code)
        facebook_articles = facebook.fetch_all_pages(country_config)
        _mark_facebook_monitors_fetched(db, country_code)
        facebook_stats = pipeline.ingest_articles(
            facebook_articles,
            stop_after_consecutive_duplicates=settings.stop_after_consecutive_duplicates,
        )
        _add_ingestion_totals(totals, facebook_stats)
        if facebook_articles or country_config.get("facebook_pages"):
            _record_ingestion_source_stat(
                db=db,
                run=run,
                source={
                    "name": "Facebook Pages",
                    "url": "https://facebook.com",
                    "source_type": "social_media",
                    "scraper": {"enabled": False},
                    "rss_feeds": [],
                },
                discovered_urls=0,
                scraped_count=0,
                rss_count=0,
                stats=facebook_stats,
                status="healthy" if facebook_stats.get("new") or facebook_stats.get("duplicate") else "no_posts",
                raw_articles=facebook_articles,
            )

        run.status = "completed"
        run.finished_at = utc_now()
        run.total_raw = totals["total"]
        run.total_new = totals["new"]
        run.total_duplicate = totals["duplicate"]
        run.total_duplicate_fuzzy = totals["duplicate_fuzzy"]
        run.total_error = totals["error"]
        run.notes = f"manual trigger; stopped_sources={totals['stopped_sources']}"
        db.commit()
        return IngestResponse(**totals)
    except Exception as exc:
        db.rollback()
        run.status = "failed"
        run.finished_at = utc_now()
        run.notes = str(exc)
        db.commit()
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    finally:
        facebook.close()
        scraper.close()
        fetcher.close()


@app.post("/api/v1/process", response_model=ProcessResponse)
def trigger_processing(
    batch_size: int = Query(default=100, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Process unprocessed articles (summarize, categorize, extract entities)."""
    pipeline = ProcessingPipeline(
        session=db,
        enable_ai=settings.enable_ai_summaries,
        api_key=settings.anthropic_api_key,
        model_path=settings.models_dir,
    )

    stats = pipeline.process_unprocessed(batch_size=batch_size)
    return ProcessResponse(**stats)


# ── Routes: Countries ────────────────────────────────────────────────

@app.get("/api/v1/countries", response_model=list[CountryResponse])
def list_countries(
    _: User = Depends(get_current_user),
):
    """List all configured countries."""
    countries = []
    for config_file in settings.countries_dir.glob("*.yaml"):
        with open(config_file, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)

        feed_count = sum(
            len(s.get("rss_feeds", []))
            for s in cfg.get("sources", [])
        )

        countries.append(CountryResponse(
            name=cfg.get("name", ""),
            code=cfg.get("code", ""),
            languages=cfg.get("languages", []),
            source_count=len(cfg.get("sources", [])),
            feed_count=feed_count,
        ))

    return countries



def _start_session(
    db: Session, user: User, *, second_factor_verified: bool,
) -> tuple[str, datetime.datetime]:
    """Issue a bearer token. The caller commits.

    Shared by signing in and by signing up, because two places minting
    sessions with their own idea of how long one lasts is how a session
    lifetime stops meaning anything.
    """
    raw_token = secrets.token_urlsafe(32)
    expires_at = utc_now() + session_lifetime(user)
    db.add(AuthToken(
        token_hash=_hash_token(raw_token),
        user_id=user.id,
        expires_at=expires_at,
        second_factor_verified=second_factor_verified,
    ))
    user.last_login_at = utc_now()
    return raw_token, expires_at


# -- Routes: Onboarding -----------------------------------------------
#
# docs/PRODUCT_DIRECTION.md section E. The operator opens a door; the
# person who holds the link does everything after it. Why it is a door
# and not a public form is argued in src/onboarding/invitations.py.

#: A chosen password is only as good as its floor, and this is the one
#: place in the product where the person choosing it is not staff.
MIN_PASSWORD_LENGTH = 12


def _invitation_to_response(invitation: ClientInvitation) -> InvitationResponse:
    return InvitationResponse(
        id=invitation.id,
        email=invitation.email,
        organisation_name=invitation.organisation_name,
        plan=invitation.plan.value if invitation.plan else None,
        country_code=invitation.country_code,
        language=invitation.language,
        status=invitation.status.value,
        invited_by=invitation.invited_by,
        note=invitation.note,
        created_at=invitation.created_at,
        expires_at=invitation.expires_at,
        accepted_at=invitation.accepted_at,
        client_id=invitation.client_id,
    )


@app.post("/api/v1/admin/onboarding/invitations", response_model=InvitationIssued)
def create_invitation(
    request: InvitationCreate,
    db: Session = Depends(get_db),
    operator: User = Depends(require_staff),
):
    """Invite one address to open an account.

    The link comes back once. Only its hash is stored, so a lost link
    is re-issued rather than looked up -- the same reason a password
    cannot be read back out of the users table.
    """
    plan = None
    if request.plan:
        try:
            plan = SubscriptionPlan(request.plan)
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Unknown plan {request.plan!r}")
    invitation, token = onboarding.issue(
        db,
        email=request.email,
        organisation_name=request.organisation_name,
        plan=plan,
        country_code=request.country_code,
        language=request.language,
        invited_by=operator.email,
        note=request.note,
        ttl=datetime.timedelta(days=request.expires_in_days),
    )
    db.commit()
    db.refresh(invitation)
    logger.info("invitation_issued", invitation_id=invitation.id)
    return InvitationIssued(
        **_invitation_to_response(invitation).model_dump(),
        accept_path=f"/onboarding/{token}",
    )


@app.get("/api/v1/admin/onboarding/invitations",
         response_model=list[InvitationResponse])
def list_invitations(
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Doors opened, and which of them somebody walked through."""
    query = db.query(ClientInvitation).order_by(desc(ClientInvitation.created_at))
    if status:
        try:
            query = query.filter(ClientInvitation.status == InvitationStatus(status))
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Unknown status {status!r}")
    return [_invitation_to_response(row) for row in query.limit(200).all()]


@app.post("/api/v1/admin/onboarding/invitations/{invitation_id}/revoke",
          response_model=InvitationResponse)
def revoke_invitation(
    invitation_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Shut a door that has not been walked through."""
    invitation = db.get(ClientInvitation, invitation_id)
    if not invitation:
        raise HTTPException(status_code=404, detail="Invitation not found")
    if invitation.status is InvitationStatus.ACCEPTED:
        raise HTTPException(
            status_code=409,
            detail=(
                "This invitation was already accepted. Deactivate the "
                "account instead; revoking the link would not close it."
            ),
        )
    invitation.status = InvitationStatus.REVOKED
    db.commit()
    db.refresh(invitation)
    return _invitation_to_response(invitation)


@app.get("/api/v1/onboarding/{token}", response_model=InvitationPreview)
def preview_invitation(token: str, db: Session = Depends(get_db)):
    """What the holder of a link sees before committing to anything."""
    try:
        invitation = onboarding.redeemable(db, token)
    except onboarding.InvitationProblem as problem:
        raise HTTPException(status_code=404, detail=str(problem))
    return InvitationPreview(
        email=invitation.email,
        organisation_name=invitation.organisation_name,
        country_code=invitation.country_code,
        language=invitation.language,
        expires_at=invitation.expires_at,
        choices=[ClientTypeChoice(**choice) for choice in onboarding.selectable()],
    )


@app.post("/api/v1/onboarding/{token}", response_model=OnboardingResult)
def accept_invitation(
    token: str,
    request: OnboardingAccept,
    db: Session = Depends(get_db),
):
    """Sign up, say what you are, and be signed in.

    The account is created here rather than when the invitation was
    issued, because the answer to "what are you" decides the
    entitlements it starts with, and an operator filling that in
    beforehand turns the question into a field somebody else already
    answered.
    """
    try:
        invitation = onboarding.redeemable(db, token)
    except onboarding.InvitationProblem as problem:
        raise HTTPException(status_code=404, detail=str(problem))

    try:
        client_type = ClientType(request.client_type)
    except ValueError:
        raise HTTPException(
            status_code=422, detail=f"Unknown client type {request.client_type!r}"
        )
    if client_type not in onboarding.SELECTABLE_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"{request.client_type!r} is not an account anybody signs up for.",
        )
    if len(request.password or "") < MIN_PASSWORD_LENGTH:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Choose a password of at least {MIN_PASSWORD_LENGTH} "
                "characters. This account can hold a list of everybody "
                "attacking you."
            ),
        )
    if db.query(User).filter(User.email == invitation.email).first():
        raise HTTPException(
            status_code=409,
            detail=(
                "An account already uses that address. Sign in instead, "
                "or ask for the password to be reset."
            ),
        )

    language = request.language or invitation.language
    client = Client(
        name=request.name.strip(),
        email=invitation.email,
        client_type=client_type,
        plan=onboarding.starting_plan(invitation, client_type),
        country_code=invitation.country_code,
        language=language,
    )
    db.add(client)
    db.flush()
    applied = onboarding.apply_defaults(db, client, client_type)
    user = User(
        email=invitation.email,
        name=(request.contact_name or request.name).strip(),
        password_hash=_hash_password(request.password),
        role=UserRole.CLIENT,
        client_id=client.id,
    )
    db.add(user)
    db.flush()
    invitation.status = InvitationStatus.ACCEPTED
    invitation.accepted_at = utc_now()
    invitation.client_id = client.id

    raw_token, expires_at = _start_session(db, user, second_factor_verified=False)
    db.commit()
    db.refresh(client)
    db.refresh(user)
    logger.info(
        "invitation_accepted",
        client_id=client.id, client_type=client_type.value,
    )
    return OnboardingResult(
        client=client_to_response(client),
        access_token=raw_token,
        expires_at=expires_at,
        user=user_to_response(user),
        applied_defaults=applied,
        identity_verification_needed=client_type in (
            ClientType.POLITICAL_FIGURE, ClientType.POLITICAL_PARTY,
            ClientType.PR_AGENCY,
        ),
        second_factor_setup_required=requires_second_factor(user),
    )


# -- Routes: Entity requests ------------------------------------------

def _entity_request_to_response(
    db: Session, record: EntityRequest,
) -> EntityRequestResponse:
    entity = db.get(Entity, record.entity_id) if record.entity_id else None
    client = db.get(Client, record.client_id)
    return EntityRequestResponse(
        id=record.id,
        client_id=record.client_id,
        client_name=client.name if client else None,
        name=record.name,
        entity_type=record.entity_type.value,
        note=record.note,
        status=record.status.value,
        watchlist_item_id=record.watchlist_item_id,
        entity_id=record.entity_id,
        entity_name=entity.name if entity else None,
        decided_by=record.decided_by,
        decision_note=record.decision_note,
        decided_at=record.decided_at,
        created_at=record.created_at,
    )


@app.post("/api/v1/clients/{client_id}/entity-requests",
          response_model=EntityRequestResponse)
def create_entity_request(
    client_id: int,
    request: EntityRequestCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Ask for a name the registry does not hold.

    Two things happen, and keeping them apart is the point. A request
    goes to an operator, because who is in the registry is curated.
    And, unless the client says otherwise, the name goes on their
    watchlist as text straight away, because the coverage is already
    there and making somebody wait for a curation decision to see it
    would be making them wait for nothing.
    """
    _authorize_client_access(user, client_id)
    client = _get_client_or_404(db, client_id)
    try:
        entity_type = EntityType(request.entity_type)
    except ValueError:
        raise HTTPException(
            status_code=422, detail=f"Unknown entity type {request.entity_type!r}"
        )
    name = request.name.strip()

    already = watchlist_resolution.resolve(
        db, name, label=name, country_code=client.country_code,
    )
    if already.resolved:
        raise HTTPException(
            status_code=409,
            detail=(
                f"The registry already holds {already.entity_name!r}. "
                "Add it to your watchlist instead of requesting it."
            ),
        )

    item = None
    if request.watch_now:
        _enforce_plan_limit(db, client, "watchlist_items")
        item = ClientWatchlistItem(
            client_id=client_id,
            item_type=WatchlistItemType.KEYWORD,
            label=name,
            value=name,
            priority=3,
            notes="Requested for the registry; matching on the text meanwhile.",
        )
        db.add(item)
        db.flush()
        _invalidate_client_dashboard_cache(db, client_id)

    record = EntityRequest(
        client_id=client_id,
        requested_by_user_id=user.id,
        name=name,
        entity_type=entity_type,
        note=request.note,
        status=EntityRequestStatus.PENDING,
        watchlist_item_id=item.id if item else None,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    logger.info("entity_requested", client_id=client_id, request_id=record.id)
    return _entity_request_to_response(db, record)


@app.get("/api/v1/clients/{client_id}/entity-requests",
         response_model=list[EntityRequestResponse])
def list_client_entity_requests(
    client_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """What this client asked for, and where each ask got to."""
    _authorize_client_access(user, client_id)
    _get_client_or_404(db, client_id)
    rows = (
        db.query(EntityRequest)
        .filter(EntityRequest.client_id == client_id)
        .order_by(desc(EntityRequest.created_at))
        .limit(200)
        .all()
    )
    return [_entity_request_to_response(db, row) for row in rows]


@app.get("/api/v1/admin/entity-requests",
         response_model=list[EntityRequestResponse])
def list_entity_requests(
    status: str = Query(default="pending"),
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Names paying clients asked for.

    Its own list, not a tier of the extraction review queue. That queue
    ranks by how many outlets carried a name; a name a client typed has
    no mentions at all and would sit under a thousand others forever.
    """
    query = db.query(EntityRequest).order_by(EntityRequest.created_at.asc())
    if status != "all":
        try:
            query = query.filter(EntityRequest.status == EntityRequestStatus(status))
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Unknown status {status!r}")
    return [_entity_request_to_response(db, row) for row in query.limit(200).all()]


@app.post("/api/v1/admin/entity-requests/{request_id}/decision",
          response_model=EntityRequestResponse)
def decide_entity_request(
    request_id: int,
    request: EntityRequestDecision,
    db: Session = Depends(get_db),
    operator: User = Depends(require_staff),
):
    """Answer one.

    Approving points the request at a registry row; it does not mint
    one. Who belongs in the registry has its own rules
    (docs/PRODUCT_DIRECTION.md section 3), and a client typing a name
    is a request for that decision, not the making of it. The client\'s
    watchlist item is then pointed at the row, so their matching stops
    being a string search and starts being the entity.
    """
    record = db.get(EntityRequest, request_id)
    if not record:
        raise HTTPException(status_code=404, detail="Request not found")
    if record.status is not EntityRequestStatus.PENDING:
        raise HTTPException(
            status_code=409,
            detail=f"This request was already {record.status.value}.",
        )
    if request.decision not in ("approved", "declined"):
        raise HTTPException(
            status_code=422, detail="Decision is 'approved' or 'declined'."
        )

    if request.decision == "approved":
        if not request.entity_id:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Approving needs the registry row this name means. "
                    "Create or find the entity first, then approve with "
                    "its id -- a client\'s typing does not make a "
                    "registry entry."
                ),
            )
        entity = db.get(Entity, request.entity_id)
        if not entity:
            raise HTTPException(status_code=404, detail="Entity not found")
        record.entity_id = entity.id
        record.status = EntityRequestStatus.APPROVED
        item = (
            db.get(ClientWatchlistItem, record.watchlist_item_id)
            if record.watchlist_item_id else None
        )
        if item is not None:
            item.item_type = WatchlistItemType.ENTITY
            item.entity_id = entity.id
            item.label = entity.name
            item.notes = None
            _invalidate_client_dashboard_cache(db, record.client_id)
    else:
        record.status = EntityRequestStatus.DECLINED

    record.decided_by = operator.email
    record.decision_note = request.note
    record.decided_at = utc_now()
    db.commit()
    db.refresh(record)
    logger.info(
        "entity_request_decided",
        request_id=record.id, decision=record.status.value,
    )
    return _entity_request_to_response(db, record)


# -- Routes: Clients / Watchlists -------------------------------------

@app.post("/api/v1/auth/login", response_model=LoginResponse)
def login(
    request: LoginRequest,
    http_request: Request,
    db: Session = Depends(get_db),
):
    """Login and create a bearer token."""
    login_key = _login_attempt_key(http_request, request.email)
    retry_after = _login_retry_after(db, login_key)
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail="Too many failed login attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    user = db.query(User).filter(User.email == request.email.lower()).first()
    if not user or not user.is_active or not _verify_password(request.password, user.password_hash):
        _record_login_failure(db, login_key)
        raise HTTPException(status_code=401, detail="Invalid email or password")

    enrolled = bool(user.totp_secret and user.totp_confirmed_at)
    if enrolled:
        if not request.totp_code:
            # Counted as a failure like any other: without it, asking
            # for the code is a free oracle for whether a password is
            # right, which is the thing throttling exists to hide.
            _record_login_failure(db, login_key)
            raise HTTPException(status_code=401, detail="Two-factor code required.")
        if not totp.verify(user.totp_secret, request.totp_code):
            # A six-digit code has a million values. Unthrottled, that
            # is an afternoon.
            _record_login_failure(db, login_key)
            raise HTTPException(status_code=401, detail="Invalid two-factor code.")

    _clear_login_failures(db, login_key)
    raw_token, expires_at = _start_session(
        db, user, second_factor_verified=enrolled,
    )
    db.commit()
    db.refresh(user)
    return LoginResponse(
        access_token=raw_token,
        expires_at=expires_at,
        user=user_to_response(user),
        second_factor_setup_required=requires_second_factor(user) and not enrolled,
    )


@app.post("/api/v1/auth/2fa/setup", response_model=TotpSetupResponse)
def start_second_factor_setup(
    http_request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generate a secret for this account. Shown once, never again.

    Re-running before confirmation replaces the unconfirmed secret,
    because somebody who lost the QR code halfway through has to be
    able to start over. Re-running after confirmation is refused:
    quietly issuing a new secret to whoever holds the session would
    make the second factor a formality.
    """
    if user.totp_secret and user.totp_confirmed_at:
        raise HTTPException(
            status_code=409,
            detail=(
                "A second factor is already enrolled for this account. "
                "Disable it with a current code before enrolling another."
            ),
        )
    secret = totp.new_secret()
    user.totp_secret = secret
    user.totp_confirmed_at = None
    db.commit()
    logger.info("second_factor_setup_started", user_id=user.id, role=user.role.value)
    uri = totp.provisioning_uri(secret, account=user.email)
    return TotpSetupResponse(
        secret=secret,
        provisioning_uri=uri,
        qr_svg=qrcode_svg.svg(uri),
    )


@app.post("/api/v1/auth/2fa/confirm", response_model=UserResponse)
def confirm_second_factor(
    request: TotpCodeRequest,
    http_request: Request,
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Prove the phone and the server agree, and unlock this session."""
    if not user.totp_secret:
        raise HTTPException(status_code=409, detail="Start setup first.")
    if not totp.verify(user.totp_secret, request.code):
        raise HTTPException(status_code=401, detail="That code did not match.")

    user.totp_confirmed_at = utc_now()
    # The session that enrolled is proved by the act of enrolling;
    # making somebody log in again here is friction with no gain.
    token = _token_from_header(db, authorization)
    if token:
        token.second_factor_verified = True
    db.commit()
    db.refresh(user)
    logger.info("second_factor_confirmed", user_id=user.id, role=user.role.value)
    return user_to_response(user)


@app.post("/api/v1/auth/2fa/disable", response_model=UserResponse)
def disable_second_factor(
    request: TotpCodeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Remove the second factor, with a current code as the proof.

    A session alone is not enough. Somebody who has stolen a session
    could otherwise turn the second factor off and keep the account.
    """
    if not user.totp_secret or not user.totp_confirmed_at:
        raise HTTPException(status_code=409, detail="No second factor is enrolled.")
    if not totp.verify(user.totp_secret, request.code):
        raise HTTPException(status_code=401, detail="That code did not match.")
    user.totp_secret = None
    user.totp_confirmed_at = None
    db.commit()
    db.refresh(user)
    logger.info("second_factor_disabled", user_id=user.id, role=user.role.value)
    return user_to_response(user)


def _token_from_header(db: Session, authorization: Optional[str]) -> Optional[AuthToken]:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    raw = authorization.split(" ", 1)[1].strip()
    return (
        db.query(AuthToken)
        .filter(AuthToken.token_hash == _hash_token(raw), AuthToken.revoked_at.is_(None))
        .first()
    )


def _login_attempt_key(request: Request, email: str) -> str:
    client_host = request.client.host if request.client else "unknown"
    return f"{client_host}:{email.strip().casefold()}"


def _login_window_start() -> datetime.datetime:
    minutes = max(settings.login_window_minutes, 1)
    return utc_now() - datetime.timedelta(minutes=minutes)


def _login_retry_after(db: Session, key: str) -> int:
    """Seconds the caller must wait, counted across every worker.

    Failures live in the database rather than per-process memory: with more
    than one uvicorn worker, in-process counters give each worker its own
    allowance, and a restart clears them entirely.
    """
    window_start = _login_window_start()
    attempts = (
        db.query(LoginAttempt.attempted_at)
        .filter(
            LoginAttempt.attempt_key == key,
            LoginAttempt.attempted_at >= window_start,
        )
        .order_by(LoginAttempt.attempted_at)
        .all()
    )
    if len(attempts) < max(settings.login_max_attempts, 1):
        return 0
    oldest = attempts[0][0]
    window_seconds = max(settings.login_window_minutes, 1) * 60
    elapsed = (utc_now() - oldest).total_seconds()
    return max(1, int(window_seconds - elapsed))


def _record_login_failure(db: Session, key: str) -> None:
    db.add(LoginAttempt(attempt_key=key, attempted_at=utc_now()))
    # Keep the table from growing without bound; expired rows throttle nobody.
    db.query(LoginAttempt).filter(
        LoginAttempt.attempted_at < _login_window_start()
    ).delete(synchronize_session=False)
    db.commit()


def _clear_login_failures(db: Session, key: str) -> None:
    db.query(LoginAttempt).filter(
        LoginAttempt.attempt_key == key
    ).delete(synchronize_session=False)
    db.commit()


@app.get("/api/v1/auth/me", response_model=UserResponse)
def get_me(user: User = Depends(get_current_user)):
    """Return the current authenticated user."""
    return user_to_response(user)


@app.post("/api/v1/auth/logout")
def logout(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    """Revoke the current bearer token."""
    if authorization and authorization.lower().startswith("bearer "):
        token_hash = _hash_token(authorization.split(" ", 1)[1].strip())
        auth = db.query(AuthToken).filter(AuthToken.token_hash == token_hash).first()
        if auth:
            auth.revoked_at = utc_now()
            db.commit()
    return {"status": "logged_out"}


@app.get("/api/v1/users", response_model=list[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """List application users."""
    return [
        user_to_response(user)
        for user in db.query(User).order_by(User.created_at.desc()).all()
    ]


@app.post("/api/v1/users", response_model=UserResponse)
def create_user(
    request: UserCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Create an application user."""
    existing = db.query(User).filter(User.email == request.email.lower()).first()
    if existing:
        raise HTTPException(status_code=409, detail="User already exists")
    user = User(
        email=request.email.lower(),
        name=request.name,
        password_hash=_hash_password(request.password),
        role=UserRole(request.role),
        client_id=request.client_id,
        is_active=request.is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user_to_response(user)


@app.get("/api/v1/admin/facebook-pages",
         response_model=list[FacebookPageMonitorResponse])
def list_facebook_pages(
    country_code: Optional[str] = None,
    monitor_type: Optional[str] = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """List admin-managed Facebook Pages used for ingestion."""
    query = db.query(FacebookPageMonitor).order_by(
        FacebookPageMonitor.is_active.desc(),
        FacebookPageMonitor.monitor_type,
        FacebookPageMonitor.name,
    )
    if country_code:
        query = query.filter(FacebookPageMonitor.country_code == country_code)
    if monitor_type:
        query = query.filter(FacebookPageMonitor.monitor_type == monitor_type)
    return [facebook_monitor_to_response(page) for page in query.all()]


@app.post("/api/v1/admin/facebook-pages",
          response_model=FacebookPageMonitorResponse)
def create_facebook_page(
    request: FacebookPageMonitorCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Create an admin-managed Facebook Page monitor."""
    monitor = FacebookPageMonitor(
        name=request.name,
        url=request.url,
        page_handle=request.page_handle or _facebook_handle_from_url(request.url),
        page_id=request.page_id,
        country_code=request.country_code,
        language=request.language,
        monitor_type=request.monitor_type,
        source_type=request.source_type,
        political_leaning=request.political_leaning,
        ownership=request.ownership,
        reliability_score=request.reliability_score,
        is_active=request.is_active,
        notes=request.notes,
    )
    db.add(monitor)
    _upsert_facebook_source(db, monitor)
    db.commit()
    db.refresh(monitor)
    return facebook_monitor_to_response(monitor)


@app.put("/api/v1/admin/facebook-pages/{monitor_id}",
         response_model=FacebookPageMonitorResponse)
def update_facebook_page(
    monitor_id: int,
    request: FacebookPageMonitorCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Update an admin-managed Facebook Page monitor."""
    monitor = db.get(FacebookPageMonitor, monitor_id)
    if not monitor:
        raise HTTPException(status_code=404, detail="Facebook Page monitor not found")

    monitor.name = request.name
    monitor.url = request.url
    monitor.page_handle = request.page_handle or _facebook_handle_from_url(request.url)
    monitor.page_id = request.page_id
    monitor.country_code = request.country_code
    monitor.language = request.language
    monitor.monitor_type = request.monitor_type
    monitor.source_type = request.source_type
    monitor.political_leaning = request.political_leaning
    monitor.ownership = request.ownership
    monitor.reliability_score = request.reliability_score
    monitor.is_active = request.is_active
    monitor.notes = request.notes
    _upsert_facebook_source(db, monitor)
    db.commit()
    db.refresh(monitor)
    return facebook_monitor_to_response(monitor)


@app.delete("/api/v1/admin/facebook-pages/{monitor_id}")
def delete_facebook_page(
    monitor_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Deactivate a Facebook Page monitor."""
    monitor = db.get(FacebookPageMonitor, monitor_id)
    if not monitor:
        raise HTTPException(status_code=404, detail="Facebook Page monitor not found")
    monitor.is_active = False
    db.commit()
    return {"status": "deactivated"}


@app.get("/api/v1/admin/facebook/status")
def get_facebook_status(
    country_code: str = "mk",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Operational status for Facebook ingestion."""
    page_count = (
        db.query(FacebookPageMonitor)
        .filter(FacebookPageMonitor.country_code == country_code)
        .count()
    )
    active_pages = (
        db.query(FacebookPageMonitor)
        .filter(
            FacebookPageMonitor.country_code == country_code,
            FacebookPageMonitor.is_active == True,
        )
        .count()
    )
    never_fetched = (
        db.query(FacebookPageMonitor)
        .filter(
            FacebookPageMonitor.country_code == country_code,
            FacebookPageMonitor.is_active == True,
            FacebookPageMonitor.last_fetched_at.is_(None),
        )
        .count()
    )
    latest_post = (
        db.query(Article)
        .join(Source, Source.id == Article.source_id)
        .filter(
            Source.country_code == country_code,
            Article.ingestion_method == "facebook",
        )
        .order_by(
            func.coalesce(
                Article.published_at, Article.fetched_at, Article.ingested_at
            ).desc()
        )
        .first()
    )
    recent_count = (
        db.query(Article)
        .join(Source, Source.id == Article.source_id)
        .filter(
            Source.country_code == country_code,
            Article.ingestion_method == "facebook",
            Article.fetched_at >= utc_now() - datetime.timedelta(days=7),
        )
        .count()
    )

    return {
        "country_code": country_code,
        "token_configured": bool(settings.facebook_access_token),
        "api_version": settings.facebook_api_version,
        "configured_pages": page_count,
        "active_pages": active_pages,
        "never_fetched_pages": never_fetched,
        "recent_facebook_posts_7d": recent_count,
        "latest_post": article_to_response(latest_post) if latest_post else None,
    }


@app.post("/api/v1/admin/facebook/fetch")
def trigger_facebook_fetch(
    country_code: str = "mk",
    process: bool = Query(default=True),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Fetch Facebook Page posts only, using admin-managed and YAML pages."""
    config_path = settings.countries_dir / f"{_code_to_filename(country_code)}.yaml"
    if not config_path.exists():
        raise HTTPException(status_code=404, detail=f"Country config not found: {country_code}")

    with open(config_path, encoding="utf-8") as f:
        country_config = yaml.safe_load(f)

    _merge_facebook_monitors(country_config, db, country_code)
    facebook = FacebookPageFetcher(
        access_token=settings.facebook_access_token,
        api_version=settings.facebook_api_version,
        delay_seconds=settings.scrape_delay_seconds,
        max_posts_per_page=settings.max_facebook_posts_per_page,
    )
    raw_articles = facebook.fetch_all_pages(country_config)
    facebook.close()

    pipeline = ProcessingPipeline(
        session=db,
        enable_ai=settings.enable_ai_summaries,
        api_key=settings.anthropic_api_key,
        model_path=settings.models_dir,
        languages=country_config.get("languages", ["en"]),
    )
    ingest_stats = pipeline.ingest_articles(raw_articles)
    process_stats = {"processed": 0, "errors": 0}
    if process and ingest_stats["new"]:
        process_stats = pipeline.process_unprocessed(batch_size=ingest_stats["new"])
    if raw_articles:
        _mark_facebook_monitors_fetched(db, country_code)

    return {
        "country_code": country_code,
        "token_configured": bool(settings.facebook_access_token),
        "raw_posts": len(raw_articles),
        "ingestion": ingest_stats,
        "processing": process_stats,
    }


@app.get("/api/v1/clients", response_model=list[ClientResponse])
def list_clients(
    client_type: Optional[str] = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """List client accounts/personas."""
    query = db.query(Client).order_by(Client.created_at.desc())
    if client_type:
        query = query.filter(Client.client_type == ClientType(client_type))
    return [client_to_response(client) for client in query.all()]


@app.post("/api/v1/clients", response_model=ClientResponse)
def create_client(
    request: ClientCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Create a client account/persona."""
    client = Client(
        name=request.name,
        email=request.email,
        client_type=ClientType(request.client_type),
        plan=SubscriptionPlan(request.plan),
        country_code=request.country_code,
        language=request.language,
        risk_tolerance=request.risk_tolerance,
        settings_json=request.settings,
    )
    db.add(client)
    db.commit()
    db.refresh(client)
    return client_to_response(client)


@app.get("/api/v1/clients/{client_id}", response_model=ClientResponse)
def get_client(
    client_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get a client account/persona."""
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    _authorize_client_access(user, client_id)
    return client_to_response(client)


@app.get("/api/v1/clients/{client_id}/watchlist",
         response_model=list[WatchlistItemResponse])
def list_client_watchlist(
    client_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List tracked items for a client."""
    _authorize_client_access(user, client_id)
    _get_client_or_404(db, client_id)
    items = (
        db.query(ClientWatchlistItem)
        .filter(ClientWatchlistItem.client_id == client_id)
        .order_by(ClientWatchlistItem.priority.asc(), ClientWatchlistItem.created_at.desc())
        .all()
    )
    return [watchlist_item_to_response(item) for item in items]


@app.post("/api/v1/clients/{client_id}/watchlist",
          response_model=WatchlistItemResponse)
def create_watchlist_item(
    client_id: int,
    request: WatchlistItemCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Add a tracked item to a client watchlist.

    Open to the client's own user, not only to staff. Section E of
    docs/PRODUCT_DIRECTION.md has the person signing up pick what they
    watch; until 29 November 2026 their own token got `403 Staff role
    required` here, so every name on every watchlist had to be typed by
    an operator and onboarding could not finish without one.

    What stops abuse is the plan limit below, which was already here and
    already counts rows rather than trusting the caller.
    """
    _authorize_client_access(user, client_id)
    client = _get_client_or_404(db, client_id)
    _enforce_plan_limit(db, client, "watchlist_items")
    if WatchlistItemType(request.item_type) == WatchlistItemType.FACEBOOK_PAGE:
        _enforce_plan_limit(db, client, "facebook_pages")
    listed = too_many_alternatives(request.value)
    if listed:
        raise HTTPException(
            status_code=422,
            detail=(
                f"This value lists {listed} alternatives and at most "
                f"{MAX_ALTERNATIVES} are matched. Split it into separate "
                "watchlist items so none of them is dropped."
            ),
        )
    item = ClientWatchlistItem(
        client_id=client_id,
        item_type=WatchlistItemType(request.item_type),
        label=request.label,
        value=request.value,
        entity_id=request.entity_id,
        source_id=request.source_id,
        facebook_page_url=request.facebook_page_url,
        priority=request.priority,
        alert_enabled=request.alert_enabled,
        response_assist_enabled=request.response_assist_enabled,
        notes=request.notes,
    )
    resolution = _resolve_watchlist_item(db, client, item)
    db.add(item)
    _invalidate_client_dashboard_cache(db, client_id)
    db.commit()
    db.refresh(item)
    response = watchlist_item_to_response(item)
    response.resolution = resolution.as_dict()
    return response


@app.delete("/api/v1/clients/{client_id}/watchlist/{item_id}")
def delete_watchlist_item(
    client_id: int,
    item_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Remove a tracked item from a client watchlist.

    The other half of letting a client pick. A client who may add up to
    their cap and never remove is a client stuck with their first three
    guesses.
    """
    _authorize_client_access(user, client_id)
    item = (
        db.query(ClientWatchlistItem)
        .filter(
            ClientWatchlistItem.client_id == client_id,
            ClientWatchlistItem.id == item_id,
        )
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Watchlist item not found")
    db.delete(item)
    _invalidate_client_dashboard_cache(db, client_id)
    db.commit()
    return {"status": "deleted"}


@app.get("/api/v1/clients/{client_id}/dashboard",
         response_model=ClientDashboardResponse)
def get_client_dashboard(
    client_id: int,
    days: int = Query(default=30, le=365),
    refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Personalized dashboard data for a client watchlist."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    now = utc_now()
    if not refresh:
        cached = (
            db.query(ClientDashboardCache)
            .filter(
                ClientDashboardCache.client_id == client_id,
                ClientDashboardCache.period_days == days,
                ClientDashboardCache.expires_at > now,
            )
            .first()
        )
        if cached:
            payload = dict(cached.payload or {})
            # Who the client is comes from the row, never from the
            # cache. Watchlist edits clear this cache, but nothing
            # clears it when the client record itself changes, so a
            # renamed, re-typed, downgraded or deactivated account kept
            # being served its old identity for the whole cache window
            # -- and client_type picks which workspace, which prompts
            # and which copy the page renders. Re-reading one row is
            # cheaper than the bug.
            payload["client"] = jsonable_encoder(client_to_response(client))
            payload["metrics"] = dict(payload.get("metrics") or {})
            payload["metrics"]["cache_status"] = "hit"
            payload["metrics"]["cache_age_seconds"] = max(
                0,
                int((now - cached.generated_at).total_seconds()),
            )
            return ClientDashboardResponse.model_validate(payload)

    watchlist = _dedupe_watchlist_items(
        db.query(ClientWatchlistItem)
        .filter(ClientWatchlistItem.client_id == client_id)
        .order_by(ClientWatchlistItem.priority.asc())
        .all()
    )

    since = utc_now() - datetime.timedelta(days=days)
    # How much coverage there is, then the newest slice of it to show.
    # The tile labelled "coverage in the last N days" was reporting
    # the length of the display slice, so it stopped at 20 and stayed
    # there however much the client was in the news.
    matched = matching_watchlist_articles(
        db, client, watchlist, since, limit=DASHBOARD_COVERAGE_CEILING,
    )
    recent_articles = matched[:20]
    # The same window again, one window earlier. A tile saying "9
    # mentions" leaves the reader to work out whether nine is a lot;
    # the comparison is the part that means something.
    previous = matching_watchlist_articles(
        db, client, watchlist,
        since - datetime.timedelta(days=days),
        limit=DASHBOARD_COVERAGE_CEILING,
        until=since,
    )
    risk_items = _build_watchlist_risk_items(db, watchlist, since)
    # What the client has to do something about. Opponent items are
    # scored on how visible the opponent is, which is useful to read
    # and never something to action, so they stay out of this count.
    high_risk_count = sum(
        1 for item in risk_items
        if item["severity"] in ("high", "critical")
        and item.get("item_type") not in MONITORED_ITEM_TYPES
    )

    metrics = {
        "period_days": days,
        "watchlist_items": len(watchlist),
        "matched_articles": len(matched),
        "previous_matched_articles": len(previous),
        # True when the count above is the ceiling rather than the
        # amount, so the page can say "500+" instead of "500".
        "matched_articles_capped": len(matched) >= DASHBOARD_COVERAGE_CEILING,
        "risk_items": len(risk_items),
        "high_risk_items": high_risk_count,
        "response_assist_items": sum(
            1 for item in watchlist if item.response_assist_enabled
        ),
    }

    metrics["cache_status"] = "miss"
    metrics["cache_age_seconds"] = 0
    response = ClientDashboardResponse(
        client=client_to_response(client),
        watchlist=[watchlist_item_to_response(item) for item in watchlist],
        metrics=metrics,
        risk_items=risk_items,
        recent_articles=[article_to_response(article) for article in recent_articles],
    )
    _store_client_dashboard_cache(db, client_id, days, response, now)
    return response


@app.get("/api/v1/clients/{client_id}/saved-topics")
def get_client_saved_topics(
    client_id: int,
    days: int = Query(default=30, le=365),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Saved topic watch stats for a client watchlist."""
    _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    topics = (
        db.query(ClientWatchlistItem)
        .filter(
            ClientWatchlistItem.client_id == client_id,
            ClientWatchlistItem.item_type.in_([
                WatchlistItemType.TOPIC,
                WatchlistItemType.KEYWORD,
                WatchlistItemType.OPPONENT,
            ]),
        )
        .order_by(ClientWatchlistItem.priority.asc(), ClientWatchlistItem.created_at.desc())
        .all()
    )
    since = utc_now() - datetime.timedelta(days=days)
    rows = []
    for item in topics:
        article_rows = articles_for_watchlist_item(db, item, since)
        articles = [row[0] for row in article_rows]
        source_names = sorted({
            article.source.name
            for article in articles
            if article.source
        })
        latest_at = None
        for article in articles:
            article_date = article.published_at or article.fetched_at or article.ingested_at
            if article_date and (latest_at is None or article_date > latest_at):
                latest_at = article_date
        validation_status = "no_coverage"
        if len(source_names) >= 5:
            validation_status = "validated"
        elif len(source_names) >= 2:
            validation_status = "multi_source"
        elif source_names:
            validation_status = "single_source"
        rows.append({
            "watchlist_item": watchlist_item_to_response(item),
            "period_days": days,
            "article_count": len(articles),
            "source_count": len(source_names),
            "validation_status": validation_status,
            "latest_at": latest_at,
            "sources": source_names[:8],
            "sample_articles": [article_to_response(article) for article in articles[:3]],
            "recommended_action": (
                "Ready for briefing; enough sources are reporting this topic."
                if validation_status == "validated"
                else "Monitor and verify; this topic is not yet broadly validated."
                if validation_status in {"single_source", "multi_source"}
                else "No recent stored coverage; broaden terms or wait for ingestion."
            ),
        })
    return rows


def compose_client_daily_brief(
    db: Session, client: Client, days: int = 1,
) -> ClientDailyBriefResponse:
    """The client's own morning brief, with no request around it.

    Lifted out of the endpoint so the 07:00 sender can post the brief
    the dashboard shows rather than composing a second, different one.
    Two things calling the same function is the only way the email and
    the screen stay the same brief.
    """
    client_id = client.id
    since = utc_now() - datetime.timedelta(days=days)
    watchlist = _dedupe_watchlist_items(
        db.query(ClientWatchlistItem)
        .filter(ClientWatchlistItem.client_id == client_id)
        .order_by(ClientWatchlistItem.priority.asc())
        .all()
    )
    # A reader's digest shows one entry per story, so eight articles
    # can collapse to two. It needs room to find six distinct ones.
    article_limit = 32 if is_general_reader(client) else 8
    matched_articles = matching_watchlist_articles(
        db, client, watchlist, since, limit=article_limit,
    )
    risk_items = _build_watchlist_risk_items(db, watchlist, since)
    evidence_brief = build_evidence_brief(matched_articles, limit=5)
    headline = _client_brief_headline(client, risk_items, matched_articles)
    summary = _client_brief_summary(
        client, matched_articles, risk_items, days=days,
        watchlist_size=len(watchlist),
    )
    recommended_actions = _client_brief_actions(client, matched_articles, risk_items)
    # A general reader gets the plain digest instead of the operator summary.
    # Both are returned: staff opening the same client still need the analyst view.
    digest = (
        build_reader_digest(
            client=client,
            articles=matched_articles,
            watchlist=watchlist,
            reach=story_reach(db, matched_articles),
            days=days,
        )
        if is_general_reader(client) else None
    )
    if digest:
        # The digest is this client's brief, not an extra panel beside
        # it. Left as they were, the headline said "Critical watchlist
        # signal on Skopje" and the copy a reader forwards ended
        # "...not as independent factual conclusions" -- the operator
        # product with the reader's digest tucked underneath it.
        headline = digest["headline"]
        summary = digest["summary"]
    copy_text = _client_brief_copy_text(
        headline=headline,
        summary=summary,
        evidence_brief=evidence_brief,
        recommended_actions=recommended_actions,
    )

    return ClientDailyBriefResponse(
        client=client_to_response(client),
        generated_at=utc_now(),
        period_days=days,
        headline=headline,
        summary=summary,
        risk_items=risk_items[:6],
        evidence_brief=evidence_brief,
        recommended_actions=recommended_actions,
        matched_articles=[article_to_response(article) for article in matched_articles],
        copy_text=copy_text,
        digest=digest,
    )


@app.get("/api/v1/clients/{client_id}/briefs/daily",
         response_model=ClientDailyBriefResponse)
def get_client_daily_brief(
    client_id: int,
    days: Optional[int] = Query(default=None, ge=1, le=30),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Client-specific daily brief from watchlist matches and risk items.

    `days` is unset by default rather than 1, so that an account on its
    first day gets the catch-up window instead of being told nothing
    changed since a yesterday it did not have. See
    `src.onboarding.first_brief`. Asking for a number still gets that
    number, and `period_days` in the response always says which was used.
    """
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    window = days if days is not None else first_brief.window_days(db, client)
    return compose_client_daily_brief(db, client, days=window)


@app.get("/api/v1/clients/{client_id}/triage",
         response_model=AgencyTriageResponse)
def get_agency_triage(
    client_id: int,
    # The page offers 7, 30 and 90 and this capped at 30, so the desk
    # could not follow the control sitting above it.
    days: int = Query(default=1, le=90),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Rank an agency's accounts by which one needs them this morning."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    if not runs_an_agency_desk(client):
        raise HTTPException(
            status_code=400,
            detail="Triage is for agency accounts that watch several names.",
        )
    since = utc_now() - datetime.timedelta(days=days)
    watchlist = _dedupe_watchlist_items(
        db.query(ClientWatchlistItem)
        .filter(ClientWatchlistItem.client_id == client_id)
        .order_by(ClientWatchlistItem.priority.asc())
        .all()
    )
    # Every account that had coverage, including the ones carrying no
    # signal. The desk answers "which of my accounts moved", and an
    # account whose story is dying down is the one the agency most
    # wants to stop briefing on -- it was dropped before it got here.
    risk_items = _build_watchlist_risk_items(db, watchlist, since, include_quiet=True)
    triage = build_agency_triage(db, watchlist, risk_items, since, days)

    return AgencyTriageResponse(
        client=client_to_response(client),
        generated_at=utc_now(),
        **triage,
    )


@app.get("/api/v1/clients/{client_id}/changes",
         response_model=AttackChangeReportResponse)
def get_attack_change_report(
    client_id: int,
    days: int = Query(default=7, le=90),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Say what is new about a figure's coverage, not how bad it is."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    if not defends_one_name(client):
        raise HTTPException(
            status_code=400,
            detail="The change report is for clients whose own name is the coverage.",
        )
    since = utc_now() - datetime.timedelta(days=days)
    # The window immediately before this one, of equal length, so the
    # comparison is like for like rather than against all history.
    previous_since = since - datetime.timedelta(days=days)
    watchlist = _dedupe_watchlist_items(
        db.query(ClientWatchlistItem)
        .filter(ClientWatchlistItem.client_id == client_id)
        .order_by(ClientWatchlistItem.priority.asc())
        .all()
    )
    current_items = _build_watchlist_risk_items(db, watchlist, since)
    previous_items = _build_watchlist_risk_items(db, watchlist, previous_since)
    # The previous call spans both windows, so this one's own detections
    # have to come out or every line would look like it was there before.
    current_ids = {
        detail.get("article_id")
        for item in current_items
        for detail in (item.get("attack_details") or [])
    }
    for item in previous_items:
        item["attack_details"] = [
            detail for detail in (item.get("attack_details") or [])
            if detail.get("article_id") not in current_ids
        ]
    report = build_attack_change_report(current_items, previous_items, days)

    return AttackChangeReportResponse(
        client=client_to_response(client),
        generated_at=utc_now(),
        **report,
    )


@app.get("/api/v1/clients/{client_id}/verification",
         response_model=VerificationDeskResponse)
def get_verification_desk(
    client_id: int,
    days: int = Query(default=7, le=90),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Rank a journalist's matched stories by how much trust they require."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    if not does_own_reporting(client):
        raise HTTPException(
            status_code=400,
            detail="The verification desk is for clients who publish their own reporting.",
        )
    since = utc_now() - datetime.timedelta(days=days)
    watchlist = _dedupe_watchlist_items(
        db.query(ClientWatchlistItem)
        .filter(ClientWatchlistItem.client_id == client_id)
        .order_by(ClientWatchlistItem.priority.asc())
        .all()
    )
    desk = _verification_desk_for(db, client, watchlist, since, days)

    return VerificationDeskResponse(
        client=client_to_response(client),
        generated_at=utc_now(),
        **desk,
    )


@app.post("/api/v1/clients/{client_id}/chat",
          response_model=ClientChatResponse)
def ask_client_intelligence(
    client_id: int,
    request: ClientChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Grounded client chat over permitted watchlist/persona data."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    _enforce_plan_feature(db, client, "intelligence_chat")
    history_limit = entitlements.ceiling(db, client, "history_days", default=request.days)
    effective_days = request.days if history_limit is None else min(request.days, history_limit)
    turn_limit = entitlements.ceiling(db, client, "chat_turns_per_conversation", default=10)
    if turn_limit is None:
        turn_limit = -1

    conversation = None
    if request.conversation_id is not None:
        conversation = _get_chat_conversation_or_404(db, client_id, request.conversation_id)
    prior_messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.conversation_id == conversation.id)
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
        .limit(12)
        .all()
        if conversation else []
    )
    prior_messages.reverse()
    prior_turns = sum(1 for message in prior_messages if message.role == "user")
    if turn_limit != -1 and prior_turns >= turn_limit:
        raise HTTPException(
            status_code=402,
            detail=f"This plan allows {turn_limit} chat turns per conversation. Start a new conversation to continue.",
        )

    settings_json = client.settings_json or {}
    wider_context_entitled = (
        user.role in (UserRole.ADMIN, UserRole.ANALYST)
        or bool(settings_json.get("chat_wider_context_enabled"))
    )
    allow_wider_context = request.include_wider_context and wider_context_entitled
    watchlist = _dedupe_watchlist_items(
        db.query(ClientWatchlistItem)
        .filter(ClientWatchlistItem.client_id == client_id)
        .order_by(ClientWatchlistItem.priority.asc())
        .all()
    )
    since = utc_now() - datetime.timedelta(days=effective_days)
    response_payload = _build_client_chat_response(
        db=db,
        client=client,
        watchlist=watchlist,
        question=request.question,
        mode=request.mode,
        since=since,
        allow_wider_context=allow_wider_context,
        requested_wider_context=request.include_wider_context,
        conversation_history=[
            {"role": message.role, "content": message.content}
            for message in prior_messages
        ],
        requested_days=request.days,
        effective_days=effective_days,
    )
    response_payload = _enhance_client_chat_with_ai(
        client=client,
        question=request.question,
        response_payload=response_payload,
        conversation_history=[
            {"role": message.role, "content": message.content}
            for message in prior_messages
        ],
    )

    now = utc_now()
    if conversation is None:
        conversation = ChatConversation(
            client_id=client.id,
            created_by_user_id=user.id,
            title=request.question.strip()[:120],
            mode=response_payload["mode"],
            is_active=True,
        )
        db.add(conversation)
        db.flush()
    conversation.mode = response_payload["mode"]
    conversation.updated_at = now

    user_message = ChatMessage(
        conversation_id=conversation.id,
        role="user",
        content=request.question.strip(),
        citations=[],
        metadata_json={
            "requested_days": request.days,
            "effective_days": effective_days,
            "wider_context_requested": request.include_wider_context,
            "wider_context_allowed": allow_wider_context,
        },
    )
    assistant_message = ChatMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=response_payload["answer"],
        citations=response_payload["citations"],
        metadata_json={
            "mode": response_payload["mode"],
            "summary": response_payload["summary"],
            "claims": response_payload["claims"],
            "legal_context": response_payload["legal_context"],
            "confidence": response_payload["confidence"],
            "restrictions": response_payload["restrictions"],
            "generation": response_payload["generation"],
            "retrieval": response_payload["retrieval"],
        },
    )
    db.add_all([user_message, assistant_message])

    briefing = SavedBriefing(
        client_id=client.id,
        briefing_type="client_chat",
        title=f"Chat - {request.question.strip()[:90]}",
        country_code=client.country_code,
        topic=request.question.strip(),
        folder=f"chat_{conversation.id}",
        tags=["chat", client.client_type.value],
        notes="Grounded client intelligence chat answer saved for audit/history.",
        payload={
            "question": request.question,
            "mode": response_payload["mode"],
            "answer": response_payload["answer"],
            "summary": response_payload["summary"],
            "conversation_id": conversation.id,
            "turn_number": prior_turns + 1,
            "restrictions": response_payload["restrictions"],
            "suggested_actions": response_payload["suggested_actions"],
            "citations": response_payload["citations"],
            "claims": response_payload["claims"],
            "legal_context": response_payload["legal_context"],
            "matched_entities": response_payload["matched_entities"],
            "generation": response_payload["generation"],
            "retrieval": response_payload["retrieval"],
        },
        source_article_ids=[article.id for article in response_payload["source_articles"]],
        confidence=response_payload["confidence"],
        created_by_user_id=user.id,
    )
    db.add(briefing)
    db.commit()
    db.refresh(briefing)
    history = (
        db.query(ChatMessage)
        .filter(ChatMessage.conversation_id == conversation.id)
        .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
        .limit(40)
        .all()
    )

    return ClientChatResponse(
        client=client_to_response(client),
        question=request.question,
        mode=response_payload["mode"],
        conversation_id=conversation.id,
        turn_number=prior_turns + 1,
        answer=response_payload["answer"],
        summary=response_payload["summary"],
        restrictions=response_payload["restrictions"],
        suggested_actions=response_payload["suggested_actions"],
        citations=response_payload["citations"],
        claims=response_payload["claims"],
        legal_context=response_payload["legal_context"],
        source_articles=[article_to_response(article) for article in response_payload["source_articles"]],
        matched_entities=response_payload["matched_entities"],
        confidence=response_payload["confidence"],
        generation=response_payload["generation"],
        retrieval=response_payload["retrieval"],
        unanswered=response_payload["unanswered"],
        history=[_chat_turn_to_response(message) for message in history],
        saved_briefing_id=briefing.id,
        disclaimer=(
            "This answer is generated from stored NewsIntel data and citations only. "
            "Verify original portal links before public use; legal claims require counsel review."
        ),
    )


@app.get(
    "/api/v1/clients/{client_id}/chat/conversations",
    response_model=list[ClientChatConversationResponse],
)
def list_client_chat_conversations(
    client_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List conversation history visible to the authenticated client account."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    _enforce_plan_feature(db, client, "intelligence_chat")
    conversations = (
        db.query(ChatConversation)
        .filter(
            ChatConversation.client_id == client_id,
            ChatConversation.is_active == True,
        )
        .order_by(ChatConversation.updated_at.desc())
        .limit(limit)
        .all()
    )
    return [_chat_conversation_to_response(item, include_messages=False) for item in conversations]


@app.get(
    "/api/v1/clients/{client_id}/chat/conversations/{conversation_id}",
    response_model=ClientChatConversationResponse,
)
def get_client_chat_conversation(
    client_id: int,
    conversation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return one client-scoped conversation and its sourced transcript."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    _enforce_plan_feature(db, client, "intelligence_chat")
    conversation = _get_chat_conversation_or_404(db, client_id, conversation_id)
    return _chat_conversation_to_response(conversation, include_messages=True)


@app.post("/api/v1/clients/{client_id}/briefs/daily/report",
          response_model=ReportResponse)
def generate_client_daily_brief_report(
    client_id: int,
    days: Optional[int] = Query(default=None, ge=1, le=30),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generate a PDF export from the client-specific daily brief.

    Unset by default, like the brief itself. A PDF of "the brief" that
    covered a different window from the brief on the screen would be
    this codebase's own recurring defect -- one thing rendered two
    ways -- printed and handed to a journalist.
    """
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    _enforce_plan_feature(db, client, "pdf_reports")
    days = days if days is not None else first_brief.window_days(db, client)
    brief = get_client_daily_brief(client_id, days, db, user)
    payload = _model_to_export_dict(brief)

    generator = BriefingExportGenerator(settings.reports_dir)
    filepath = generator.generate_client_daily_brief(client, payload)
    date_to = utc_now()
    date_from = date_to - datetime.timedelta(days=days)
    report = Report(
        title=f"Client Daily Brief - {client.name}",
        country_code=client.country_code,
        format=ReportFormat.PDF,
        categories_filter={
            "type": "client_daily_brief",
            "client_id": client_id,
        },
        date_from=date_from,
        date_to=date_to,
        file_path=str(filepath),
        article_count=len(payload.get("matched_articles") or []),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return ReportResponse(
        report_id=report.id,
        file_path=str(filepath),
        article_count=report.article_count,
        categories=["client_daily_brief"],
        date_range=f"{date_from.strftime('%Y-%m-%d')} to {date_to.strftime('%Y-%m-%d')}",
    )


@app.get("/api/v1/clients/{client_id}/usage",
         response_model=ClientUsageResponse)
def get_client_usage(
    client_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return plan limits and current usage for a client."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    limits = _plan_limits(client.plan)
    usage = _plan_usage(db, client_id)
    return ClientUsageResponse(
        client=client_to_response(client),
        plan=client.plan.value,
        limits=limits["limits"],
        usage=usage,
        features=limits["features"],
    )


@app.get("/api/v1/clients/{client_id}/entitlements",
         response_model=ClientEntitlementsResponse)
def get_client_entitlements(
    client_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """What this client may do, how much is left, and the grants behind it.

    The client's own screen reads this: a refusal has to be able to say
    "two of your three drafts are left, and they come back on the 28th",
    and that cannot be reconstructed from a tier name.
    """
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    grants = (
        db.query(ClientEntitlement)
        .filter(ClientEntitlement.client_id == client_id)
        .order_by(ClientEntitlement.created_at.desc())
        .all()
    )
    return ClientEntitlementsResponse(
        client=client_to_response(client),
        plan=client.plan.value,
        features=entitlements.entitlement_report(db, client),
        grants=[EntitlementResponse.model_validate(row, from_attributes=True) for row in grants],
    )


@app.post("/api/v1/admin/clients/{client_id}/entitlements",
          response_model=EntitlementResponse)
def grant_client_entitlement(
    client_id: int,
    request: EntitlementGrantRequest,
    db: Session = Depends(get_db),
    staff: User = Depends(require_staff),
):
    """Grant a feature to a client. This is the billing system.

    Payment arrives by bank transfer against an invoice and somebody here
    talks to every client before they pay, so an operator recording the
    grant is the whole of it. Rows are additive and never edited: who
    granted what, when, and on whose say-so stays readable.
    """
    client = _get_client_or_404(db, client_id)
    try:
        row = entitlements.grant(
            db, client, request.feature,
            quantity=request.quantity,
            period=request.period,
            starts_at=request.starts_at,
            ends_at=request.ends_at,
            granted_by=staff.email,
            note=request.note,
        )
    except KeyError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    db.commit()
    db.refresh(row)
    logger.info(
        "entitlement_granted",
        client_id=client_id,
        feature=request.feature,
        quantity=request.quantity,
        period=request.period,
        granted_by=staff.email,
    )
    return EntitlementResponse.model_validate(row, from_attributes=True)


def _identity_verification_response(client: Client) -> IdentityVerificationResponse:
    return IdentityVerificationResponse(
        client_id=client.id,
        client_name=client.name,
        identity_verified=client.identity_verified_at is not None,
        identity_verified_at=client.identity_verified_at,
        verified_by=client.verified_by,
        verification_note=client.verification_note,
    )


@app.get("/api/v1/admin/clients/{client_id}/identity-verification",
         response_model=IdentityVerificationResponse)
def get_client_identity_verification(
    client_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """What is on record about who this account belongs to."""
    return _identity_verification_response(_get_client_or_404(db, client_id))


@app.post("/api/v1/admin/clients/{client_id}/identity-verification",
          response_model=IdentityVerificationResponse)
def set_client_identity_verification(
    client_id: int,
    request: IdentityVerificationRequest,
    db: Session = Depends(get_db),
    staff: User = Depends(require_staff),
):
    """Record, or withdraw, that this account is the figure it names.

    Manual on purpose. The volume is tens of accounts and the cost of
    getting one wrong is a statement published in somebody else's name,
    which no automated check is worth. An operator writes down what they
    saw -- mail from the party's own domain, a phone call, a letter --
    and their own address goes on the record beside it.

    Withdrawing is the same route with ``verified: false``: the note is
    kept and the timestamp cleared, so a revocation does not erase why
    the account was trusted in the first place.
    """
    client = _get_client_or_404(db, client_id)
    if request.verified and not (request.note or "").strip():
        raise HTTPException(
            status_code=422,
            detail="Say how the identity was established.",
        )
    client.identity_verified_at = utc_now() if request.verified else None
    client.verified_by = staff.email
    if request.note:
        client.verification_note = request.note
    db.commit()
    db.refresh(client)
    logger.info(
        "client_identity_verification_set",
        client_id=client_id,
        verified=request.verified,
        verified_by=staff.email,
    )
    return _identity_verification_response(client)


@app.post("/api/v1/admin/briefs/daily/send")
def send_client_daily_briefs_now(
    country_code: str = "mk",
    dry_run: bool = True,
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    """Send this morning's brief to every account that wants one.

    `dry_run` defaults to true for the same reason the weekly send does:
    this puts something in a client's inbox, and that should take a
    deliberate act. A dry run composes every message in full -- subject,
    both bodies, headers -- and sends none, so what it reports is what
    would go out.
    """
    from src.delivery import daily_brief_email

    transport = daily_brief_email.CollectingTransport() if dry_run else None
    report = daily_brief_email.send_daily_briefs(
        db, country_code=country_code, transport=transport,
    )
    if dry_run:
        db.rollback()
    body = report.as_dict()
    body["dry_run"] = dry_run
    if dry_run and transport is not None:
        body["would_send"] = len(transport.messages)
        body["subjects"] = [message["Subject"] for message in transport.messages]
    return body


@app.post("/api/v1/admin/clients/{client_id}/daily-brief")
def set_client_daily_brief(
    client_id: int,
    enabled: bool = True,
    db: Session = Depends(get_db),
    staff: User = Depends(require_staff),
):
    """Turn the 07:00 brief on or off for one account.

    Operator-set rather than a one-click token in the footer: the
    address is the one on the account and the brief is part of what the
    account is for, so this is a service setting and not a mailing
    list. The footer says who to tell.
    """
    from src.delivery import daily_brief_email

    client = _get_client_or_404(db, client_id)
    stored = dict(client.settings_json or {})
    stored[daily_brief_email.SETTING] = bool(enabled)
    # Reassigned rather than mutated: SQLAlchemy does not see a change
    # inside a JSON column that was edited in place, so the setting
    # would have been read back as whatever it was before.
    client.settings_json = stored
    db.commit()
    db.refresh(client)
    logger.info(
        "client_daily_brief_setting_changed",
        client_id=client_id, enabled=bool(enabled), changed_by=staff.email,
    )
    return {
        "client_id": client.id,
        "client_name": client.name,
        "daily_brief_email": daily_brief_email.wants_the_brief(client),
        "has_address": bool((client.email or "").strip()),
    }


@app.post("/api/v1/admin/watchlist/resolve")
def resolve_watchlist_names(
    country_code: str = "mk",
    client_id: Optional[int] = None,
    apply: bool = False,
    db: Session = Depends(get_db),
    staff: User = Depends(require_staff),
):
    """Attach registry entities to watchlist names that have none.

    Every item created before this existed carries a string and no id,
    because the create route took `entity_id` from its caller and
    resolved nothing. This is the pass that catches up.

    `apply` defaults to false and the route is a report until it is
    set: an operator should be able to read what a run would change to
    whose watchlist before it changes it.
    """
    query = (
        db.query(ClientWatchlistItem)
        .join(Client, Client.id == ClientWatchlistItem.client_id)
        .filter(Client.country_code == country_code)
        .filter(ClientWatchlistItem.item_type.in_([
            WatchlistItemType.ENTITY, WatchlistItemType.OPPONENT,
        ]))
        .filter(ClientWatchlistItem.entity_id.is_(None))
    )
    if client_id is not None:
        query = query.filter(ClientWatchlistItem.client_id == client_id)

    rows = query.order_by(ClientWatchlistItem.client_id, ClientWatchlistItem.id).all()
    resolved, ambiguous, unknown = [], [], []
    for item in rows:
        client = db.get(Client, item.client_id)
        outcome = watchlist_resolution.resolve(
            db, item.value, label=item.label,
            country_code=client.country_code if client else country_code,
        )
        record = {
            "client_id": item.client_id,
            "watchlist_item_id": item.id,
            "typed": item.value,
            **outcome.as_dict(),
        }
        if outcome.resolved:
            resolved.append(record)
            if apply:
                item.entity_id = outcome.entity_id
                _invalidate_client_dashboard_cache(db, item.client_id)
        elif outcome.reason == "ambiguous":
            ambiguous.append(record)
        else:
            unknown.append(record)

    if apply and resolved:
        db.commit()
        logger.info(
            "watchlist_names_resolved",
            country_code=country_code, applied=len(resolved), by=staff.email,
        )
    else:
        db.rollback()

    return {
        "country_code": country_code,
        "applied": bool(apply),
        "considered": len(rows),
        # Nothing is lost by leaving one unresolved: the text still
        # matches, which is how every one of these has been matching.
        "resolved": resolved,
        "ambiguous": ambiguous,
        "unresolved": unknown,
    }


@app.get("/api/v1/admin/features")
def list_sellable_features(_: User = Depends(require_staff)):
    """The catalogue an operator can grant from, with what each one means."""
    return {
        "features": [
            {
                "name": name,
                "kind": feature.kind.value,
                "label": feature.label,
                "meaning": {
                    "stock": "A ceiling on how many may exist at once. Deleting one frees its slot.",
                    "flow": "Spent per use in each period. Deleting the result does not give one back.",
                    "ceiling": "A number that shapes behaviour. Never consumed.",
                    "switch": "On above zero, off at zero.",
                }[feature.kind.value],
            }
            for name, feature in sorted(entitlements.FEATURES.items())
        ]
    }


@app.post("/api/v1/clients/{client_id}/party-briefing",
          response_model=PartyBriefingResponse)
def generate_party_briefing(
    client_id: int,
    request: PartyBriefingRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Prepare a press-conference briefing from stored news/social coverage."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    _enforce_plan_feature(db, client, "campaign_war_room")
    # Prepared for this account to stand behind at a podium. Same
    # reasoning as the response pack; the PDF route calls this function.
    _require_verified_identity(client, "press_brief")
    entitlements.check(db, client, "press_brief")

    date_to = request.date_to or utc_now()
    date_from = request.date_from or (date_to - datetime.timedelta(days=30))
    if date_from > date_to:
        raise HTTPException(status_code=400, detail="date_from must be before date_to")

    watchlist = _dedupe_watchlist_items(
        db.query(ClientWatchlistItem)
        .filter(ClientWatchlistItem.client_id == client_id)
        .order_by(ClientWatchlistItem.priority.asc())
        .all()
    )
    rows = _party_briefing_articles(
        db=db,
        client=client,
        topic=request.topic,
        requirements=" ".join(filter(None, [
            request.requirements or "",
            " ".join(request.include_entities or []),
            " ".join(request.include_opponents or []),
        ])),
        watchlist=watchlist if request.include_watchlist else [],
        date_from=date_from,
        date_to=date_to,
        limit=request.max_articles,
    )
    articles = [row[0] for row in rows]

    attack_categories = {}
    # Which article produced each count, so the press question built
    # from it can hand the spokesperson something to read.
    attack_details = []
    sources = set()
    for article, _, _ in rows:
        sources.add(article.source.name if article.source else "Unknown")
        text_value = f"{article.title} {article.content or ''}".lower()
        categories = _attack_categories(text_value)
        for category in categories:
            attack_categories[category] = attack_categories.get(category, 0) + 1
        if categories:
            attack_details.append({
                "categories": categories,
                "reported_by": article.source.name if article.source else None,
                "title": article.title,
                "url": article.url,
                "published_at": article.published_at,
            })

    coverage_summary = _build_party_coverage_summary(
        topic=request.topic,
        objective=request.objective,
        articles=articles,
        source_count=len(sources),
        date_from=date_from,
        date_to=date_to,
    )
    talking_points = _build_party_talking_points(
        topic=request.topic,
        objective=request.objective,
        requirements=request.requirements,
        articles=articles,
        attack_categories=attack_categories,
    )
    outline = _build_press_conference_outline(request.topic, request.objective, articles)
    risk_warnings = _party_risk_warnings(articles, attack_categories)
    legal_context = (
        macedonian_legal_context(
            db,
            client.country_code,
            request.topic,
            request.requirements,
            allegation_categories=attack_categories,
        )
        if request.include_legal_context else []
    )
    evidence_brief = build_evidence_brief(articles)
    citation_pack = build_citation_pack(evidence_brief)
    evidence_buckets = _party_evidence_buckets(db, articles)
    claim_support_matrix = build_claim_support_matrix(
        topic=request.topic,
        requirements=request.requirements,
        articles=articles,
        legal_context=legal_context,
        extra_claims=[
            *[f"Entity to mention: {item}" for item in request.include_entities],
            *[f"Opponent/claim to address: {item}" for item in request.include_opponents],
        ],
    )
    confidence = assess_briefing_confidence(
        articles=articles,
        source_count=len(sources),
        legal_context=legal_context,
    )
    grounding_contract = build_grounding_contract(
        evidence_brief=evidence_brief,
        citation_pack=citation_pack,
        claim_support_matrix=claim_support_matrix,
        legal_context=legal_context,
        confidence=confidence,
    )
    claims_to_verify = build_claims_to_verify(
        topic=request.topic,
        requirements=request.requirements,
        articles=articles,
        legal_context=legal_context,
    )
    claims_to_verify.extend(claim_matrix_verification_notes(claim_support_matrix))
    do_not_say = _party_do_not_say_unless_verified(
        articles=articles,
        legal_context=legal_context,
        requirements=request.requirements,
    )
    do_not_say.extend(claim_matrix_do_not_say(claim_support_matrix))
    press_questions = build_press_questions(
        topic=request.topic,
        claim_support_matrix=claim_support_matrix,
        # The bucket is "single_source_claims". Asking for
        # "single_source" returned [] every time, so the generator
        # that raises "only one outlet has reported this" never fired
        # -- on briefings where most of the material was single-source.
        single_source_claims=evidence_buckets.get("single_source_claims", []),
        one_story_claims=evidence_buckets.get("one_story_claims", []),
        attack_details=attack_details,
        legal_context=legal_context,
        attack_categories=attack_categories,
        opponents=_opponent_coverage(articles, request.include_opponents or []),
        grounding_contract=grounding_contract,
    )
    briefing_strategy = party_briefing_strategy(
        topic=request.topic,
        objective=request.objective,
        audience=request.audience,
        tone=request.tone,
        evidence_brief=evidence_brief,
        citation_pack=citation_pack,
        claim_support_matrix=claim_support_matrix,
        claims_to_verify=claims_to_verify,
        do_not_say=do_not_say,
        risk_warnings=risk_warnings,
        legal_context=legal_context,
        grounding_contract=grounding_contract,
        attack_categories=attack_categories,
        source_count=len(sources),
        article_count=len(articles),
    )
    draft_outputs = party_draft_outputs(
        topic=request.topic,
        objective=request.objective,
        audience=request.audience,
        tone=request.tone,
        evidence_brief=evidence_brief,
        claims_to_verify=claims_to_verify,
        legal_context=legal_context,
        briefing_strategy=briefing_strategy,
    )
    party_generation = grounded_work_product_generation(
        task=(
            f"Prepare an evidence-bound press-conference briefing on {request.topic}. "
            f"Objective: {request.objective or 'explain the verified position clearly'}."
        ),
        instructions=(
            f"Audience: {request.audience or 'general public'}. Tone: {request.tone or 'statesmanlike'}. "
            "The answer should be a concise opening statement. Claims must remain attributed "
            "to sources; legal references are not legal conclusions."
        ),
        citation_pack=citation_pack,
        legal_context=legal_context,
        language=client.language,
    )
    if party_generation.accepted:
        generated = party_generation.payload
        coverage_summary = generated["summary"]
        talking_points = [
            f"{claim['text']} {' '.join(f'[{label}]' for label in claim['citation_labels'])}"
            for claim in generated["claims"]
        ]
        draft_outputs["ai_evidence_bound_opening"] = {
            "text": generated["answer"],
            "status": "internal_review",
            "grounding_validated": True,
            "language": client.language,
        }
        briefing_strategy["ai_recommended_actions"] = generated["suggested_actions"]

    return PartyBriefingResponse(
        client=client_to_response(client),
        topic=request.topic,
        objective=request.objective,
        audience=request.audience,
        tone=request.tone,
        date_range=(
            f"{date_from.strftime('%Y-%m-%d')} to "
            f"{date_to.strftime('%Y-%m-%d')}"
        ),
        coverage_summary=coverage_summary,
        verified_facts=evidence_buckets["verified_facts"],
        one_story_claims=evidence_buckets["one_story_claims"],
        single_source_claims=evidence_buckets["single_source_claims"],
        evidence_brief=evidence_brief,
        citation_pack=citation_pack,
        claim_support_matrix=claim_support_matrix,
        claims_to_verify=claims_to_verify,
        confidence=confidence,
        generation=party_generation.metadata(),
        grounding_contract=grounding_contract,
        briefing_strategy=briefing_strategy,
        suggested_talking_points=talking_points,
        press_conference_outline=outline,
        press_questions=press_questions,
        draft_outputs=draft_outputs,
        do_not_say_unless_verified=do_not_say,
        risk_warnings=risk_warnings,
        legal_context=legal_context,
        source_articles=[article_to_response(article) for article in articles],
        disclaimer=(
            "This briefing is communications intelligence, not legal advice. "
            "Use official legal texts and qualified Macedonian counsel before making legal claims."
        ),
    )


@app.post("/api/v1/clients/{client_id}/party-briefing/report",
          response_model=ReportResponse)
def generate_party_briefing_report(
    client_id: int,
    request: PartyBriefingRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generate a client-ready PDF from a party briefing request."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    _enforce_plan_feature(db, client, "pdf_reports")
    briefing = generate_party_briefing(client_id, request, db, user)
    payload = _model_to_export_dict(briefing)

    generator = BriefingExportGenerator(settings.reports_dir)
    filepath = generator.generate_party_briefing(client, payload)
    date_from = request.date_from or (utc_now() - datetime.timedelta(days=30))
    date_to = request.date_to or utc_now()
    report = Report(
        title=f"Party Briefing - {request.topic}",
        country_code=client.country_code,
        format=ReportFormat.PDF,
        categories_filter={
            "type": "party_briefing",
            "client_id": client_id,
            "topic": request.topic,
        },
        date_from=date_from,
        date_to=date_to,
        file_path=str(filepath),
        article_count=len(payload.get("source_articles") or []),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return ReportResponse(
        report_id=report.id,
        file_path=str(filepath),
        article_count=report.article_count,
        categories=["party_briefing"],
        date_range=payload.get("date_range", ""),
    )


@app.get("/api/v1/clients/{client_id}/response-pack/{watchlist_item_id}",
         response_model=ResponsePackResponse)
def get_response_pack(
    client_id: int,
    watchlist_item_id: int,
    days: int = Query(default=30, le=365),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generate a first-pass response pack for a tracked risk item."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    _enforce_plan_feature(db, client, "response_assistant")
    # The drafts below are first person -- "We have seen the recent
    # claims concerning X" -- and the PDF route is this same function
    # plus a renderer, so the check belongs here and not on the export.
    _require_verified_identity(client, "response_draft")
    # This endpoint writes the draft with a model call, so it is the
    # thing being metered, not the PDF export downstream of it. Checked
    # before the work and spent after, so a generation that fails on our
    # side does not cost the client one of their drafts.
    entitlements.check(db, client, "response_draft")
    item = (
        db.query(ClientWatchlistItem)
        .filter(
            ClientWatchlistItem.client_id == client_id,
            ClientWatchlistItem.id == watchlist_item_id,
        )
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Watchlist item not found")

    since = utc_now() - datetime.timedelta(days=days)
    matched_rows = articles_for_watchlist_item(db, item, since)
    # How much coverage there is, before either cap below. The pack
    # used to report its own slice bounds as the amount of coverage.
    matched_total = len(matched_rows)
    # Analysed over everything that matched, the way the dashboard
    # does it. Built from the first twelve rows instead, the pack
    # disagreed with the dashboard that opened it -- same window, same
    # watchlist item, two different totals on two screens.
    risk_item = _risk_item_from_article_rows(db, item, matched_rows)
    source_articles = [row[0] for row in matched_rows[:8]]
    pack = build_response_pack(
        db, client, item, risk_item, source_articles, since,
        matched_total=matched_total,
    )

    # One draft per item per day: clicking "Build response" twice on
    # the same item is not two drafts.
    entitlements.consume(
        db, client, "response_draft",
        key=f"watchlist:{watchlist_item_id}:{utc_now().date().isoformat()}",
    )
    db.commit()
    return ResponsePackResponse(
        client=client_to_response(client),
        watchlist_item=watchlist_item_to_response(item),
        severity=pack["severity"],
        situation_summary=pack["situation_summary"],
        evidence_brief=pack["evidence_brief"],
        citation_pack=pack["citation_pack"],
        claim_support_matrix=pack["claim_support_matrix"],
        claims_to_verify=pack["claims_to_verify"],
        confidence=pack["confidence"],
        generation=pack["generation"],
        grounding_contract=pack["grounding_contract"],
        attack_analysis=pack["attack_analysis"],
        precedent=pack["precedent"],
        response_strategy=pack["response_strategy"],
        recommended_posture=pack["recommended_posture"],
        legal_review_flags=pack["legal_review_flags"],
        legal_context=pack["legal_context"],
        legal_articles=pack["legal_articles"],
        situation=pack["situation"],
        evidence_steps=pack["evidence_steps"],
        draft_responses=pack["draft_responses"],
        source_articles=[article_to_response(article) for article in source_articles],
        disclaimer=(
            "This is communications support and legal-risk triage, not legal advice. "
            "Use a qualified Macedonian lawyer for final legal positions."
        ),
    )


@app.post("/api/v1/clients/{client_id}/response-pack/{watchlist_item_id}/report",
          response_model=ReportResponse)
def generate_response_pack_report(
    client_id: int,
    watchlist_item_id: int,
    days: int = Query(default=30, le=365),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generate a client-ready PDF directly from a response pack."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    _enforce_plan_feature(db, client, "pdf_reports")
    pack = get_response_pack(client_id, watchlist_item_id, days, db, user)
    payload = _model_to_export_dict(pack)

    generator = BriefingExportGenerator(settings.reports_dir)
    filepath = generator.generate_response_pack(client, payload)
    date_to = utc_now()
    date_from = date_to - datetime.timedelta(days=days)
    report = Report(
        title=f"Response Pack - {payload.get('watchlist_item', {}).get('label', watchlist_item_id)}",
        country_code=client.country_code,
        format=ReportFormat.PDF,
        categories_filter={
            "type": "response_pack",
            "client_id": client_id,
            "watchlist_item_id": watchlist_item_id,
        },
        date_from=date_from,
        date_to=date_to,
        file_path=str(filepath),
        article_count=len(payload.get("source_articles") or []),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return ReportResponse(
        report_id=report.id,
        file_path=str(filepath),
        article_count=report.article_count,
        categories=["response_pack"],
        date_range=f"{date_from.strftime('%Y-%m-%d')} to {date_to.strftime('%Y-%m-%d')}",
    )


@app.get("/api/v1/clients/{client_id}/attack-timeline/{watchlist_item_id}")
def get_attack_timeline(
    client_id: int,
    watchlist_item_id: int,
    days: int = Query(default=30, le=365),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Show how a tracked attack/risk item appeared and spread."""
    _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    item = (
        db.query(ClientWatchlistItem)
        .filter(
            ClientWatchlistItem.client_id == client_id,
            ClientWatchlistItem.id == watchlist_item_id,
        )
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Watchlist item not found")

    since = utc_now() - datetime.timedelta(days=days)
    rows = articles_for_watchlist_item(db, item, since)
    review_map = _attack_review_map(
        db,
        [item.id],
        [article.id for article, _, _ in rows],
    )
    events = []
    source_counts = {}
    category_counts = {}

    for article, sentiment, mention_count in rows:
        event_at = article.published_at or article.fetched_at or article.ingested_at
        detail = _apply_attack_review(
            _attack_detail_for_article(item, article),
            review_map.get((item.id, article.id)),
        )
        categories = detail["categories"] if detail["is_attack"] else []
        attack_language = detail["is_attack"]
        source_name = article.source.name if article.source else "Unknown"
        source_counts[source_name] = source_counts.get(source_name, 0) + 1
        for category in categories:
            category_counts[category] = category_counts.get(category, 0) + 1

        events.append({
            "article_id": article.id,
            "title": article.title,
            "url": article.url,
            "source_name": source_name,
            "source_type": article.source.source_type if article.source else "unknown",
            "reliability_score": article.source.reliability_score if article.source else None,
            "published_at": article.published_at.isoformat() if article.published_at else None,
            "fetched_at": article.fetched_at.isoformat() if article.fetched_at else None,
            "event_at": event_at.isoformat() if event_at else None,
            "sentiment": sentiment,
            "mention_count": mention_count or 1,
            "attack_language": attack_language,
            # An attack the analyzer found and would not attribute. The
            # timeline called these "mention", which is the one reading
            # the sentence rules out.
            "unattributed_attack": detail.get("unattributed_attack", False),
            "attack_categories": categories,
            "attacker": detail.get("attacker"),
            "target": detail.get("target"),
            "allegation": detail.get("allegation"),
            "quote": detail.get("quote"),
            "attack_confidence": detail.get("confidence"),
            "attack_confidence_label": detail.get("confidence_label"),
            "extraction_basis": detail.get("extraction_basis", []),
            "ingestion_method": article.ingestion_method,
            "platform": article.platform,
        })

    events.sort(key=lambda event: event["event_at"] or "")
    first_event = events[0] if events else None
    last_event = events[-1] if events else None
    amplifiers = sorted(
        [{"source_name": name, "count": count} for name, count in source_counts.items()],
        key=lambda row: row["count"],
        reverse=True,
    )
    source_count = len(source_counts)
    attack_event_count = sum(1 for event in events if event["attack_language"])
    negative_event_count = sum(1 for event in events if event["sentiment"] is not None and event["sentiment"] < -0.05)
    if source_count >= 5:
        spread_label = "broad_spread"
    elif source_count >= 2:
        spread_label = "multi_source"
    elif source_count == 1:
        spread_label = "single_source"
    else:
        spread_label = "no_recent_spread"

    if attack_event_count >= 3 and source_count >= 3:
        recommended_urgency = "Prepare a source-cited response in the current news cycle and keep legal review on standby."
    elif attack_event_count:
        recommended_urgency = "Prepare a cautious holding response and monitor whether the claim spreads beyond the first sources."
    elif events:
        recommended_urgency = "Monitor mentions and avoid escalating unless attack language or broader spread appears."
    else:
        recommended_urgency = "No recent events found for this tracked item."

    timeline_summary = (
        f"{len(events)} recent events across {source_count} sources; "
        f"{attack_event_count} attack-language signals and {negative_event_count} negative sentiment signals."
    )

    return {
        "watchlist_item": watchlist_item_to_response(item),
        "period_days": days,
        "event_count": len(events),
        "source_count": source_count,
        "attack_event_count": attack_event_count,
        "negative_event_count": negative_event_count,
        "spread_label": spread_label,
        "timeline_summary": timeline_summary,
        "recommended_urgency": recommended_urgency,
        "first_seen_at": first_event.get("event_at") if first_event else None,
        "last_seen_at": last_event.get("event_at") if last_event else None,
        "first_seen": first_event,
        "amplifiers": amplifiers,
        "attack_categories": category_counts,
        "events": events,
    }


@app.get("/api/v1/clients/{client_id}/incidents",
         response_model=list[IncidentResponse])
def list_client_incidents(
    client_id: int,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List saved attack/risk case files for a client."""
    _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    query = (
        db.query(ClientIncident)
        .filter(ClientIncident.client_id == client_id)
        .order_by(ClientIncident.updated_at.desc(), ClientIncident.created_at.desc())
    )
    if status:
        query = query.filter(ClientIncident.status == IncidentStatus(status))
    return [incident_to_response(incident) for incident in query.all()]


@app.post("/api/v1/clients/{client_id}/incidents",
          response_model=IncidentResponse)
def create_client_incident(
    client_id: int,
    request: IncidentCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Save a response pack or risk signal as a client case file."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    _enforce_plan_limit(db, client, "incidents")
    if request.watchlist_item_id:
        item = (
            db.query(ClientWatchlistItem)
            .filter(
                ClientWatchlistItem.client_id == client_id,
                ClientWatchlistItem.id == request.watchlist_item_id,
            )
            .first()
        )
        if not item:
            raise HTTPException(status_code=404, detail="Watchlist item not found")

    now = utc_now()
    incident = ClientIncident(
        client_id=client_id,
        watchlist_item_id=request.watchlist_item_id,
        title=request.title,
        severity=request.severity,
        status=IncidentStatus(request.status),
        summary=request.summary,
        recommended_posture=request.recommended_posture,
        legal_review_flags=request.legal_review_flags,
        evidence_steps=request.evidence_steps,
        draft_responses=request.draft_responses,
        source_article_ids=request.source_article_ids,
        first_seen_at=now,
        last_seen_at=now,
    )
    db.add(incident)
    db.flush()
    _seed_incident_evidence_from_articles(db, incident, request.source_article_ids)
    db.commit()
    db.refresh(incident)
    return incident_to_response(incident)


@app.patch("/api/v1/clients/{client_id}/incidents/{incident_id}",
           response_model=IncidentResponse)
def update_client_incident(
    client_id: int,
    incident_id: int,
    request: IncidentUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Update status/details for a saved client case file."""
    _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    incident = (
        db.query(ClientIncident)
        .filter(
            ClientIncident.client_id == client_id,
            ClientIncident.id == incident_id,
        )
        .first()
    )
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    if request.title is not None:
        incident.title = request.title
    if request.severity is not None:
        incident.severity = request.severity
    if request.status is not None:
        incident.status = IncidentStatus(request.status)
    if request.summary is not None:
        incident.summary = request.summary
    if request.recommended_posture is not None:
        incident.recommended_posture = request.recommended_posture
    if request.legal_review_flags is not None:
        incident.legal_review_flags = request.legal_review_flags
    if request.evidence_steps is not None:
        incident.evidence_steps = request.evidence_steps
    if request.draft_responses is not None:
        incident.draft_responses = request.draft_responses
    if request.source_article_ids is not None:
        incident.source_article_ids = request.source_article_ids

    incident.last_seen_at = utc_now()
    db.commit()
    db.refresh(incident)
    return incident_to_response(incident)


@app.get("/api/v1/clients/{client_id}/incidents/{incident_id}/evidence",
         response_model=list[EvidenceResponse])
def list_incident_evidence(
    client_id: int,
    incident_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List preserved evidence for a case file."""
    _authorize_client_access(user, client_id)
    _get_incident_or_404(db, client_id, incident_id)
    evidence = (
        db.query(ClientIncidentEvidence)
        .filter(ClientIncidentEvidence.incident_id == incident_id)
        .order_by(ClientIncidentEvidence.captured_at.desc())
        .all()
    )
    return [evidence_to_response(item) for item in evidence]


@app.post("/api/v1/clients/{client_id}/incidents/{incident_id}/evidence",
          response_model=EvidenceResponse)
def create_incident_evidence(
    client_id: int,
    incident_id: int,
    request: EvidenceCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Attach a URL/article/screenshot reference to a case file."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    _enforce_plan_feature(db, client, "evidence_archive")
    _get_incident_or_404(db, client_id, incident_id)
    evidence = ClientIncidentEvidence(
        incident_id=incident_id,
        article_id=request.article_id,
        url=request.url,
        title=request.title,
        source_name=request.source_name,
        evidence_type=request.evidence_type,
        published_at=request.published_at,
        content_hash=request.content_hash,
        screenshot_path=request.screenshot_path,
        notes=request.notes,
    )
    db.add(evidence)
    db.commit()
    db.refresh(evidence)
    return evidence_to_response(evidence)


# ── Routes: Alerts ───────────────────────────────────────────────────

@app.post("/api/v1/clients/{client_id}/incidents/{incident_id}/report",
          response_model=ReportResponse)
def generate_incident_report(
    client_id: int,
    incident_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generate a client-ready PDF dossier for an incident case file."""
    client = _get_client_or_404(db, client_id)
    _authorize_client_access(user, client_id)
    _enforce_plan_feature(db, client, "pdf_reports")
    incident = _get_incident_or_404(db, client_id, incident_id)
    evidence_items = (
        db.query(ClientIncidentEvidence)
        .filter(ClientIncidentEvidence.incident_id == incident_id)
        .order_by(ClientIncidentEvidence.captured_at.asc())
        .all()
    )

    generator = IncidentReportGenerator(settings.reports_dir)
    filepath = generator.generate(client, incident, evidence_items)

    date_from = incident.first_seen_at or incident.created_at
    date_to = incident.last_seen_at or utc_now()
    report = Report(
        title=f"Incident Report - {incident.title}",
        country_code=client.country_code,
        format=ReportFormat.PDF,
        categories_filter={
            "type": "incident",
            "client_id": client_id,
            "incident_id": incident_id,
        },
        date_from=date_from,
        date_to=date_to,
        file_path=str(filepath),
        article_count=len(evidence_items),
    )
    db.add(report)
    db.commit()
    db.refresh(report)

    return ReportResponse(
        report_id=report.id,
        file_path=str(filepath),
        article_count=len(evidence_items),
        categories=["incident"],
        date_range=(
            f"{date_from.strftime('%Y-%m-%d')} to "
            f"{date_to.strftime('%Y-%m-%d')}"
        ),
    )
def _alert_owner_client_id(alert: Alert) -> Optional[int]:
    """The client an alert was set up for, when it was set up for one."""
    value = (alert.criteria or {}).get("client_id")
    return value if isinstance(value, int) else None


def _alert_belongs_to_user(alert: Alert, user: User) -> bool:
    """Whether this alert is the caller's to see.

    An alert is owned by the email that created it, and staff create
    them for clients from inside the client's own workspace. Keyed on
    email alone, an operator could set up watchlist alerts for an
    account, see them in their own list, and the client would open
    Alerts and find nothing -- monitored, and not told.
    """
    if alert.user_email and user.email.lower() == alert.user_email.lower():
        return True
    return (
        user.client_id is not None
        and _alert_owner_client_id(alert) == user.client_id
    )


def _authorize_alert_access(user: User, alert: Alert) -> None:
    """Whether this caller may read this alert's own record.

    `_authorize_alert_email` asks only whether the caller's address is
    the one that created the alert. The listing stopped asking that
    when it turned out operators create alerts from inside a client's
    workspace, so the client saw notifications from alerts they did
    not create -- and then could neither open the history nor mark one
    read, because those two still asked the old question. Measured 1
    December 2026: unread returned the row with 200, and both of the
    others answered 403, so the client had a badge that could not be
    cleared.
    """
    if user.role in (UserRole.ADMIN, UserRole.ANALYST):
        return
    if _alert_belongs_to_user(alert, user):
        return
    raise HTTPException(status_code=403, detail="Alert access denied")


def _alert_response(alert: Alert) -> dict:
    return {
        "id": alert.id,
        "name": alert.name,
        # Who set it up and who it is for. Neither was reported, so a
        # client could not tell their own alert from one an operator
        # had configured on their behalf.
        "user_email": alert.user_email,
        "client_id": _alert_owner_client_id(alert),
        "alert_type": alert.alert_type.value,
        "channel": alert.channel.value,
        "criteria": alert.criteria,
        "is_active": alert.is_active,
        "total_triggers": alert.total_triggers,
        "last_triggered_at": (
            alert.last_triggered_at.isoformat() if alert.last_triggered_at else None
        ),
    }


def _risk_suggestion_alert_payload(request: RiskAlertSuggestionCreate) -> tuple[AlertType, dict]:
    criteria = dict(request.criteria or {})
    suggestion_type = request.suggestion_type
    if suggestion_type == "risk_threshold":
        criteria.setdefault("risk_score_gte", 70)
        criteria.setdefault("window_hours", 24)
        return AlertType.RISK_SCORE, criteria
    if suggestion_type == "story_spread":
        criteria.setdefault("source_count_gte", 3)
        criteria.setdefault("status", "validated")
        criteria.setdefault("window_hours", 24)
        return AlertType.STORY_SPREAD, criteria
    if suggestion_type == "attack_theme":
        criteria.setdefault("count_gte", 3)
        criteria.setdefault("window_hours", 24)
        return AlertType.ATTACK_THEME, criteria
    if suggestion_type == "watchlist_negative_story":
        criteria.setdefault("risk_score_gte", 55)
        criteria.setdefault("window_hours", 24)
        return AlertType.RISK_SCORE, criteria
    raise HTTPException(status_code=400, detail=f"Unsupported risk suggestion type: {suggestion_type}")


@app.post("/api/v1/alerts/from-risk-suggestion")
def create_alert_from_risk_suggestion(
    request: RiskAlertSuggestionCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Create an actionable alert rule from a political-risk suggestion."""
    _authorize_alert_email(user, request.user_email)
    alert_type, criteria = _risk_suggestion_alert_payload(request)
    try:
        channel = AlertChannel(request.channel)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    alert = Alert(
        name=request.label,
        user_email=request.user_email,
        alert_type=alert_type,
        channel=channel,
        criteria=criteria,
        channel_config={},
        country_code=request.country_code,
        cooldown_minutes=request.cooldown_minutes,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)

    return _alert_response(alert)


@app.post("/api/v1/alerts/json")
def create_alert_json(
    request: AlertCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Create a new alert rule from a JSON body."""
    _authorize_alert_email(user, request.user_email)
    try:
        alert_type = AlertType(request.alert_type)
        channel = AlertChannel(request.channel)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    existing = (
        db.query(Alert)
        .filter(
            Alert.name == request.name,
            Alert.user_email == request.user_email,
            Alert.alert_type == alert_type,
            Alert.country_code == request.country_code,
        )
        .first()
    )
    if existing:
        existing.channel = channel
        existing.criteria = request.criteria
        existing.channel_config = request.channel_config or {}
        existing.cooldown_minutes = request.cooldown_minutes
        existing.is_active = True
        db.commit()
        db.refresh(existing)
        return _alert_response(existing)

    alert = Alert(
        name=request.name,
        user_email=request.user_email,
        alert_type=alert_type,
        channel=channel,
        criteria=request.criteria,
        channel_config=request.channel_config or {},
        country_code=request.country_code,
        cooldown_minutes=request.cooldown_minutes,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)

    return _alert_response(alert)


@app.post("/api/v1/alerts")
def create_alert(
    name: str,
    user_email: str,
    alert_type: str,         # entity, keyword, category, sentiment, volume
    channel: str,            # email, webhook, telegram, in_app
    criteria: dict,          # flexible JSON — see Alert model for examples
    channel_config: dict = None,
    country_code: Optional[str] = None,
    cooldown_minutes: int = 60,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Create a new alert rule."""
    _authorize_alert_email(user, user_email)
    alert = Alert(
        name=name,
        user_email=user_email,
        alert_type=AlertType(alert_type),
        channel=AlertChannel(channel),
        criteria=criteria,
        channel_config=channel_config or {},
        country_code=country_code,
        cooldown_minutes=cooldown_minutes,
    )
    db.add(alert)
    db.commit()

    return {
        "id": alert.id,
        "name": alert.name,
        "alert_type": alert.alert_type.value,
        "channel": alert.channel.value,
        "criteria": alert.criteria,
        "is_active": alert.is_active,
    }


def _readable_alerts(db: Session) -> tuple[list[Alert], list[int]]:
    """Every alert the ORM can actually read, and the ids of those it cannot.

    One row with a stored value the enum does not define took the whole
    listing down with a 500. In the browser that 500 arrived without CORS
    headers, so the request failed outright and the Alerts screen rendered
    its empty state: a client whose alerts were firing was shown a page that
    reads exactly like having none configured.

    The rows are loaded one at a time so a single unreadable one costs only
    itself. Alert counts are in the tens, so the extra queries are free, and
    silence here is the one outcome worth paying to avoid.
    """
    ids = [row[0] for row in db.execute(select(Alert.__table__.c.id)).all()]
    alerts: list[Alert] = []
    unreadable: list[int] = []
    for alert_id in ids:
        try:
            alert = db.get(Alert, alert_id)
        except Exception:
            # Deliberately broad: the point is that nothing a single stored
            # row contains can hide the others.
            db.rollback()
            unreadable.append(alert_id)
            continue
        if alert is not None:
            alerts.append(alert)
    if unreadable:
        logger.error(
            "alert_rows_unreadable",
            alert_ids=unreadable,
            hint="stored value outside the enum; the row is skipped, not shown",
        )
    return alerts, unreadable


@app.get("/api/v1/alerts")
def list_alerts(
    response: Response,
    user_email: Optional[str] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List all alerts, optionally filtered by user."""
    readable, unreadable = _readable_alerts(db)
    if unreadable:
        response.headers["X-Unreadable-Alerts"] = str(len(unreadable))
    if user.role == UserRole.CLIENT:
        # Their own, plus the ones set up for their account by whoever
        # was operating the workspace.
        alerts = [
            alert for alert in readable
            if _alert_belongs_to_user(alert, user)
        ]
        return [_alert_response(alert) for alert in alerts]
    if user_email:
        readable = [
            alert for alert in readable
            if (alert.user_email or "").lower() == user_email.lower()
        ]
    return [_alert_response(a) for a in readable]


@app.delete("/api/v1/alerts/{alert_id}")
def delete_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Deactivate an alert."""
    alert = db.get(Alert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    _authorize_alert_email(user, alert.user_email)
    alert.is_active = False
    db.commit()
    return {"status": "deactivated"}


@app.get("/api/v1/alerts/{alert_id}/notifications")
def get_alert_notifications(
    alert_id: int,
    limit: int = Query(default=20, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get notification history for an alert."""
    alert = db.get(Alert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    _authorize_alert_access(user, alert)
    notifications = (
        db.query(AlertNotification)
        .filter(AlertNotification.alert_id == alert_id)
        .order_by(AlertNotification.sent_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": n.id,
            "alert_id": n.alert_id,
            "articles_matched": n.articles_matched,
            "payload": n.payload,
            "channel": n.channel.value,
            "sent_at": n.sent_at.isoformat(),
            "delivered": n.delivered,
            "is_read": n.is_read,
        }
        for n in notifications
    ]


@app.get("/api/v1/notifications/unread")
def get_unread_notifications(
    user_email: str,
    limit: int = Query(default=50, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get unread in-app notifications for a user."""
    _authorize_alert_email(user, user_email)
    rows = (
        db.query(AlertNotification, Alert)
        .join(Alert, Alert.id == AlertNotification.alert_id)
        .filter(
            AlertNotification.channel == AlertChannel.IN_APP,
            AlertNotification.is_read == False,
        )
        .order_by(AlertNotification.sent_at.desc())
        .all()
    )
    # Delivered on the same rule the listing uses. Filtered on the
    # creating email alone, every notification from an alert an
    # operator set up for a client arrived in the operator's inbox
    # and never in the client's.
    notifications = [
        notification for notification, alert in rows
        if (alert.user_email or "").lower() == user_email.lower()
        or (
            user.role == UserRole.CLIENT
            and _alert_belongs_to_user(alert, user)
        )
    ][:limit]
    return [
        {
            "id": n.id,
            "alert_id": n.alert_id,
            "articles_matched": n.articles_matched,
            "payload": n.payload,
            "sent_at": n.sent_at.isoformat(),
        }
        for n in notifications
    ]


@app.post("/api/v1/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Mark a notification as read."""
    notification = db.get(AlertNotification, notification_id)
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")
    alert = db.get(Alert, notification.alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Notification not found")
    _authorize_alert_access(user, alert)
    notification.is_read = True
    db.commit()
    return {"status": "read"}


# ── Routes: Sentiment ────────────────────────────────────────────────

@app.get("/api/v1/entities/{entity_id}/sentiment")
def get_entity_sentiment(
    entity_id: int,
    days: int = Query(default=30, le=365),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """
    Get sentiment analysis for an entity over time.

    Returns overall sentiment, trend direction, and per-article scores.
    """
    entity = db.get(Entity, entity_id)
    if not entity:
        raise HTTPException(status_code=404, detail="Entity not found")

    since = utc_now() - datetime.timedelta(days=days)
    previous_start = since - datetime.timedelta(days=days)

    # Recent mentions with sentiment
    recent = (
        db.query(EntityMention, Article)
        .join(Article)
        .filter(
            EntityMention.entity_id == entity_id,
            EntityMention.sentiment_score.isnot(None),
            Article.published_at >= since,
            active_article_filter(),
        )
        .order_by(Article.published_at.desc())
        .all()
    )

    # Previous period for trend comparison
    previous = (
        db.query(EntityMention)
        .join(Article)
        .filter(
            EntityMention.entity_id == entity_id,
            EntityMention.sentiment_score.isnot(None),
            Article.published_at >= previous_start,
            Article.published_at < since,
            active_article_filter(),
        )
        .all()
    )

    recent_scores = [m.sentiment_score for m, _ in recent]
    previous_scores = [m.sentiment_score for m in previous]

    # Compute trend
    analyzer = SentimentAnalyzer()
    trend = analyzer.compute_sentiment_trend(recent_scores, previous_scores)

    # Build timeline data (daily averages)
    daily_scores: dict[str, list[float]] = {}
    for mention, article in recent:
        if article.published_at:
            day_key = article.published_at.strftime("%Y-%m-%d")
            daily_scores.setdefault(day_key, []).append(mention.sentiment_score)

    timeline = [
        {
            "date": day,
            "avg_sentiment": round(sum(scores) / len(scores), 4),
            "article_count": len(scores),
            "min_sentiment": round(min(scores), 4),
            "max_sentiment": round(max(scores), 4),
        }
        for day, scores in sorted(daily_scores.items())
    ]

    return {
        "entity": {
            "id": entity.id,
            "name": entity.name,
            "type": entity.entity_type.value,
        },
        "period_days": days,
        "total_scored_mentions": len(recent_scores),
        "overall_sentiment": round(
            sum(recent_scores) / max(len(recent_scores), 1), 4
        ),
        "sentiment_label": (
            "positive" if sum(recent_scores) / max(len(recent_scores), 1) > 0.05
            else "negative" if sum(recent_scores) / max(len(recent_scores), 1) < -0.05
            else "neutral"
        ),
        "trend": trend,
        "timeline": timeline,
        "recent_mentions": [
            {
                "article_id": article.id,
                "title": article.title,
                "url": article.url,
                "published_at": (
                    article.published_at.isoformat() if article.published_at else None
                ),
                "sentiment_score": mention.sentiment_score,
                "context": mention.context_snippet,
            }
            for mention, article in recent[:20]
        ],
    }


# ── Health check ─────────────────────────────────────────────────────

# Tables whose absence means this process is pointed at something that
# is not this product's database.
READINESS_TABLES = ("articles", "clients", "users")


@app.get("/health")
def health_check():
    """Liveness: this process is running and answering.

    Deliberately checks nothing else. Liveness answers "should I be
    restarted", and restarting the API does not repair a database, so a
    dependency failure must not make this fail. Readiness is below.
    """
    return {
        "status": "ok",
        "checks": "none",
        "timestamp": utc_now().isoformat(),
    }


@app.get("/health/ready")
def readiness_check(response: Response, db: Session = Depends(get_db)):
    """Readiness: this process can actually serve a request.

    /health answered "ok" without ever touching the database, and the
    container healthcheck polled it. With Postgres unreachable or the
    pool exhausted the API still returned 200, the orchestrator saw a
    healthy container, and every real request failed. Nothing could tell
    the difference between a working API and a process that was merely
    still running.
    """
    checks: dict[str, dict] = {}
    ready = True

    try:
        db.execute(text("select 1"))
        checks["database"] = {"ok": True, "detail": "Connection usable."}
    except Exception as error:  # noqa: BLE001 - any failure means not ready
        ready = False
        # This endpoint is unauthenticated, because an orchestrator has
        # no token. A driver error can carry the connection string, the
        # host and the user, so the caller gets the fact and the log
        # gets the reason.
        logger.error("Readiness check failed on database: %s", error)
        checks["database"] = {"ok": False, "detail": "Database is not reachable."}

    if checks["database"]["ok"]:
        try:
            inspector = sqlalchemy_inspect(db.get_bind())
            present = set(inspector.get_table_names())
            missing = [name for name in READINESS_TABLES if name not in present]
            checks["schema"] = {
                "ok": not missing,
                "detail": (
                    "Core tables present."
                    if not missing else
                    f"Missing tables: {', '.join(missing)}. Run migrations."
                ),
            }
            ready = ready and not missing
        except Exception as error:  # noqa: BLE001
            ready = False
            logger.error("Readiness check failed on schema: %s", error)
            checks["schema"] = {"ok": False, "detail": "Schema could not be inspected."}

    # Reported, deliberately not gated on. Without an NER model the API
    # serves every request correctly and extracts nobody outside the
    # curated registry -- a real degradation, and not one a restart
    # fixes, so turning it into a 503 would take a working API offline
    # and change nothing. See ner_model_report for what it costs.
    ner = ner_model_report()
    checks["entity_extraction"] = {
        "ok": ner["ok"],
        "detail": ner["detail"],
        "blocks_readiness": False,
        "missing_models": ner["missing"],
    }

    if not ready:
        response.status_code = 503

    return {
        "status": "ready" if ready else "not_ready",
        "checks": checks,
        "timestamp": utc_now().isoformat(),
    }


# ── Helpers ──────────────────────────────────────────────────────────

def _get_client_or_404(db: Session, client_id: int) -> Client:
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    return client


def _authorize_client_access(user: User, client_id: int):
    if user.role in (UserRole.ADMIN, UserRole.ANALYST):
        return
    if user.role == UserRole.CLIENT and user.client_id == client_id:
        return
    raise HTTPException(status_code=403, detail="Client access denied")


def _report_client_id(report: Report) -> Optional[int]:
    """Owning client recorded on a report, when it was generated for one."""
    return (report.categories_filter or {}).get("client_id")


def _authorize_report_access(user: User, report: Report):
    """Apply the same ownership rule the report listing uses."""
    if user.role in (UserRole.ADMIN, UserRole.ANALYST):
        return
    if (
        user.role == UserRole.CLIENT
        and user.client_id is not None
        and _report_client_id(report) == user.client_id
    ):
        return
    raise HTTPException(status_code=403, detail="Report access denied")


def _get_chat_conversation_or_404(
    db: Session,
    client_id: int,
    conversation_id: int,
) -> ChatConversation:
    conversation = (
        db.query(ChatConversation)
        .filter(
            ChatConversation.id == conversation_id,
            ChatConversation.client_id == client_id,
            ChatConversation.is_active == True,
        )
        .first()
    )
    if not conversation:
        raise HTTPException(status_code=404, detail="Chat conversation not found")
    return conversation


def _chat_turn_to_response(message: ChatMessage) -> ClientChatTurnResponse:
    return ClientChatTurnResponse(
        id=message.id,
        role=message.role,
        content=message.content,
        citations=message.citations or [],
        metadata=message.metadata_json or {},
        created_at=message.created_at,
    )


def _chat_conversation_to_response(
    conversation: ChatConversation,
    include_messages: bool,
) -> ClientChatConversationResponse:
    messages = list(conversation.messages) if include_messages else []
    return ClientChatConversationResponse(
        id=conversation.id,
        client_id=conversation.client_id,
        title=conversation.title,
        mode=conversation.mode,
        message_count=len(conversation.messages),
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[_chat_turn_to_response(message) for message in messages],
    )


def _authorize_alert_email(user: User, user_email: str):
    if user.role in (UserRole.ADMIN, UserRole.ANALYST):
        return
    if user.role == UserRole.CLIENT and user.email.lower() == user_email.lower():
        return
    raise HTTPException(status_code=403, detail="Alert access denied")


def _scheduler_pid_file() -> Path:
    return settings.base_dir / "data" / "scheduler.pid"


def _scheduler_heartbeat_file() -> Path:
    return settings.base_dir / "data" / "scheduler_heartbeat.json"


def _backup_dir() -> Path:
    path = settings.base_dir / "data" / "backups"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _config_backup_dir() -> Path:
    path = settings.base_dir / "config" / "backups"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _process_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform.startswith("win"):
        result = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}"],
            capture_output=True,
            text=True,
            check=False,
        )
        return str(pid) in result.stdout
    try:
        import os
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _read_scheduler_heartbeat() -> Optional[dict]:
    """The scheduler's own record of itself, shared through the data volume."""
    heartbeat = _scheduler_heartbeat_file()
    if not heartbeat.exists():
        return None
    try:
        return json.loads(heartbeat.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _scheduler_runs_here(payload: Optional[dict]) -> bool:
    """Whether the scheduler's process is one this API process could signal.

    The data directory is shared with the scheduler container, so the pid file
    can hold a pid from another pid namespace, where it names an unrelated
    local process. Only act on it when the heartbeat says we are that host.
    """
    host = (payload or {}).get("host")
    return host is None or host == socket.gethostname()


def _scheduler_control_error() -> Optional[str]:
    """Why this process must not start or stop the scheduler itself, if so."""
    if _IS_PRODUCTION:
        return (
            "The production deployment runs the scheduler as its own service. "
            "Start or stop it through the container manager."
        )
    payload = _read_scheduler_heartbeat()
    if not _scheduler_runs_here(payload):
        return (
            f"The scheduler is running on host {payload.get('host')}, not here. "
            "Signalling its pid from this process would hit an unrelated process."
        )
    return None


def _scheduler_process_status() -> dict:
    pid_file = _scheduler_pid_file()
    payload = _read_scheduler_heartbeat()
    managed_here = _scheduler_runs_here(payload)
    pid = None
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
        except ValueError:
            pid = None
    running = _process_running(pid) if (pid and managed_here) else False
    if pid and managed_here and not running:
        pid_file.unlink(missing_ok=True)
    return {
        "pid": pid,
        "running": running,
        "host": (payload or {}).get("host"),
        "managed_here": managed_here,
        "pid_file": str(pid_file),
    }


def _scheduler_heartbeat_status() -> dict:
    heartbeat = _scheduler_heartbeat_file()
    if not heartbeat.exists():
        return {
            "exists": False,
            "path": str(heartbeat),
            "age_minutes": None,
            "healthy": False,
            "payload": None,
        }
    try:
        payload = json.loads(heartbeat.read_text(encoding="utf-8"))
        raw_seen = payload.get("updated_at")
        seen_at = datetime.datetime.fromisoformat(raw_seen) if raw_seen else None
        age_minutes = (
            round((utc_now() - seen_at).total_seconds() / 60)
            if seen_at else None
        )
        # The scheduler reports the interval it actually runs on; this process
        # may not share its INGESTION_INTERVAL_MINUTES.
        interval = payload.get("interval_minutes") or settings.ingestion_interval_minutes
        healthy = age_minutes is not None and age_minutes <= interval * 2
        return {
            "exists": True,
            "path": str(heartbeat),
            "age_minutes": age_minutes,
            "healthy": healthy,
            "payload": payload,
        }
    except Exception as exc:
        return {
            "exists": True,
            "path": str(heartbeat),
            "age_minutes": None,
            "healthy": False,
            "payload": None,
            "error": str(exc),
        }


def _source_admin_response(source: Optional[Source]) -> Optional[dict]:
    if not source:
        return None
    yaml_config = _find_source_config(_load_country_config(source.country_code), source.name)
    yaml_ops = _source_yaml_operational(yaml_config)
    return {
        "source_id": source.id,
        "name": source.name,
        "url": source.url,
        "country_code": source.country_code,
        "language": source.language,
        "reliability_score": source.reliability_score,
        "source_type": source.source_type,
        "political_leaning": source.political_leaning,
        "ownership": source.ownership,
        "is_active": source.is_active,
        "rss_feeds": source.rss_feeds or [],
        "last_fetched_at": source.last_fetched_at,
        **yaml_ops,
    }


def _source_yaml_operational(source_config: Optional[dict]) -> dict:
    scraper = (source_config or {}).get("scraper") or {}
    rss_feeds = (source_config or {}).get("rss_feeds") or []
    return {
        "yaml_configured": bool(source_config),
        "scraper_enabled": bool(scraper.get("enabled")),
        "rss_enabled": bool((source_config or {}).get("rss_enabled", True)) and bool(rss_feeds),
        "yaml_note": scraper.get("note") or (source_config or {}).get("note"),
        "min_word_count": scraper.get("min_word_count"),
        "listing_urls": scraper.get("listing_urls") or [],
    }


def _load_country_config(country_code: str) -> dict:
    path = settings.countries_dir / f"{_code_to_filename(country_code)}.yaml"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Country config not found: {country_code}")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _write_country_config(country_code: str, country_config: dict) -> dict:
    path = settings.countries_dir / f"{_code_to_filename(country_code)}.yaml"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Country config not found: {country_code}")
    stamp = utc_now().strftime("%Y%m%d-%H%M%S")
    backup = _config_backup_dir() / f"{path.stem}-{stamp}.yaml"
    shutil.copy2(path, backup)
    text = yaml.safe_dump(country_config, sort_keys=False, allow_unicode=True, width=120)
    path.write_text(text, encoding="utf-8")
    return {"path": str(path), "backup": str(backup), "updated_at": utc_now().isoformat()}


def _find_source_config(country_config: dict, source_name: str) -> Optional[dict]:
    for source in country_config.get("sources", []):
        if source.get("name") == source_name:
            return source
    return None


def _persist_source_config_to_yaml(source: Source, request: SourceUpdate) -> Optional[dict]:
    country_config = _load_country_config(source.country_code)
    source_config = _find_source_config(country_config, source.name)
    if not source_config:
        return {"status": "not_found", "message": "Source is not present in the country YAML config."}

    for field in ("language", "source_type", "political_leaning", "ownership", "reliability_score"):
        value = getattr(request, field)
        if value is not None:
            source_config[field] = value
    if request.is_active is not None:
        source_config["is_active"] = request.is_active
    if request.rss_enabled is not None:
        source_config["rss_enabled"] = request.rss_enabled
    scraper = source_config.setdefault("scraper", {})
    if request.scraper_enabled is not None:
        scraper["enabled"] = request.scraper_enabled
    if request.min_word_count is not None:
        scraper["min_word_count"] = request.min_word_count
    if request.note is not None:
        scraper["note"] = request.note

    result = _write_country_config(source.country_code, country_config)
    result["status"] = "persisted"
    return result


def _source_config_validation_report(country_code: str, db: Session) -> dict:
    country_config = _load_country_config(country_code)
    db_sources = {
        source.name: source
        for source in db.query(Source).filter(Source.country_code == country_code).all()
    }
    rows = [
        _source_config_validation_row(source_config, db_sources.get(source_config.get("name", "")))
        for source_config in country_config.get("sources", [])
    ]
    db_only = sorted(set(db_sources) - {row["source_name"] for row in rows})
    summary = {
        "total_sources": len(rows),
        "healthy_count": len([row for row in rows if row["status"] == "healthy"]),
        "warning_count": len([row for row in rows if row["status"] == "warning"]),
        "critical_count": len([row for row in rows if row["status"] == "critical"]),
        "disabled_count": len([row for row in rows if row["status"] == "disabled"]),
        "db_only_count": len(db_only),
        "issue_count": sum(len(row["issues"]) for row in rows) + len(db_only),
    }
    recommendations = []
    if summary["critical_count"]:
        recommendations.append("Fix critical source config issues before relying on scheduled ingestion.")
    if summary["warning_count"]:
        recommendations.append("Review warning-level selector/RSS metadata gaps during source polish.")
    if db_only:
        recommendations.append("Some DB sources are not represented in YAML; reconcile DB seed/config state.")
    if not recommendations:
        recommendations.append("Source configuration looks ready for scraper/RSS preflight.")
    return {
        "country_code": country_code,
        "config_path": str(settings.countries_dir / f"{_code_to_filename(country_code)}.yaml"),
        "summary": summary,
        "recommendations": recommendations,
        "sources": rows,
        "db_only_sources": db_only,
    }


def _sync_source_config_to_db(source_config: dict, country_code: str, db: Session) -> dict:
    name = source_config.get("name") or ""
    url = source_config.get("url") or ""
    if not name or not url:
        return {
            "status": "skipped",
            "source_id": None,
            "name": name,
            "url": url,
            "changes": ["missing_name_or_url"],
        }

    source = (
        db.query(Source)
        .filter(Source.country_code == country_code)
        .filter(or_(Source.url == url, Source.name == name))
        .first()
    )
    values = {
        "name": name,
        "url": url,
        "country_code": country_code,
        "language": source_config.get("language", "mk"),
        "reliability_score": float(source_config.get("reliability_score", 0.5)),
        "source_type": source_config.get("source_type", "news"),
        "political_leaning": source_config.get("political_leaning", "unknown"),
        "ownership": source_config.get("ownership"),
        "rss_feeds": source_config.get("rss_feeds") or [],
        "is_active": bool(source_config.get("is_active", True)),
    }
    if not source:
        source = Source(**values)
        db.add(source)
        db.flush()
        return {
            "status": "created",
            "source_id": source.id,
            "name": source.name,
            "url": source.url,
            "changes": sorted(values.keys()),
        }

    changes = []
    for field, value in values.items():
        if getattr(source, field) != value:
            setattr(source, field, value)
            changes.append(field)
    if changes:
        db.flush()
    return {
        "status": "updated" if changes else "unchanged",
        "source_id": source.id,
        "name": source.name,
        "url": source.url,
        "changes": changes,
    }


# How far the operator queue counts before it reports a floor. Far
# beyond a morning's work, and bounded so one badly configured
# country cannot make the count unbounded.
FIX_QUEUE_BACKLOG_CEILING = 500

# How many stored articles the quality audit will put through the
# scraper's heuristics in one request. The checks run in Python, so
# this bounds the work; `issue_count_capped` says when it bit.
ARTICLE_QUALITY_SCAN_CEILING = 600


def _operations_fix_queue(country_code: str, limit: int, db: Session, user: User) -> list[dict]:
    items: list[dict] = []

    def add_item(priority: str, area: str, title: str, detail: str, action: str, **extra) -> None:
        items.append({
            "priority": priority,
            "area": area,
            "title": title,
            "detail": detail,
            "suggested_action": action,
            **extra,
        })

    config_validation = _source_config_validation_report(country_code, db)
    for source in config_validation.get("sources", []):
        for issue in source.get("issues", []):
            add_item(
                "p0" if issue.get("severity") == "critical" else "p2",
                "source_config",
                f"{source.get('source_name') or 'Unnamed source'}: {issue.get('field')}",
                issue.get("message", ""),
                issue.get("suggested_fix", "Review source YAML config."),
                source_name=source.get("source_name"),
                source_url=source.get("source_url"),
                source_id=source.get("db_source_id"),
            )

    source_health = list_ingestion_source_health(country_code=country_code, db=db, _=user)
    for source in source_health.get("sources", []):
        status = source.get("status")
        if status in SETTLED_SOURCE_STATUSES:
            continue
        if source.get("is_active") is False:
            # Switched off on purpose. Its last crawl failed because
            # nobody is crawling it.
            continue
        if (
            source.get("source_type") == "social_media"
            and source.get("raw_count", 0) == 0
            and source.get("error_count", 0) == 0
        ):
            continue
        add_item(
            "p0" if status in {"failing", "no_links", "error"} else "p1",
            "source_health",
            f"{source.get('source_name')}: ingestion {str(status).replace('_', ' ')}",
            (
                f"{source.get('raw_count', 0)} raw, {source.get('new_count', 0)} new, "
                f"{source.get('failed_count', 0)} failed, {source.get('error_count', 0)} errors."
            ),
            "Open source drilldown, then run scraper preflight for this source.",
            source_name=source.get("source_name"),
            source_url=source.get("source_url"),
            source_stat_id=source.get("id"),
        )

    # The queue's badge is a backlog, not a page: ask the audit for as
    # many issues as the queue's own ceiling allows rather than the 25
    # this list happens to show, or `by_area.article_quality` reports
    # the page size and stops moving when the operator clears items.
    article_quality = audit_article_quality(
        country_code=country_code,
        limit=min(limit, ARTICLE_QUALITY_SCAN_CEILING),
        method="all",
        db=db,
        _=user,
    )
    # How often the same page came back from the same source. Seven
    # captures of one portal's homepage arrived as seven identical
    # rows, and the operator's real move is to fix that scraper's
    # selector, not to exclude the same page seven times.
    repeats: dict[tuple, int] = {}
    for issue in article_quality.get("issues", []):
        key = (issue.get("source_name"), issue.get("title"))
        repeats[key] = repeats.get(key, 0) + 1
    for issue in article_quality.get("issues", [])[:limit]:
        reasons = issue.get("reasons", [])
        repeat_count = repeats.get((issue.get("source_name"), issue.get("title")), 1)
        repeat_note = (
            f" Same page stored {repeat_count} times from this source; "
            "check the scraper selector."
            if repeat_count > 1 else ""
        )
        add_item(
            "p1",
            "article_quality",
            f"{issue.get('source_name')}: {issue.get('title')}",
            f"Reasons: {', '.join(reasons) if reasons else 'quality issue'}.{repeat_note}",
            "Review the article; approve if valid or exclude it from active intelligence.",
            article_id=issue.get("article_id"),
            source_name=issue.get("source_name"),
            url=issue.get("url"),
        )

    attack_backlog = build_attack_review_backlog(
        attack_review_queue(
            country_code=country_code, days=30, status="all", limit=250, db=db, _=user,
        ).get("candidates", []),
        utc_now(),
    )
    for row in attack_backlog["worst"][:limit]:
        shaky = (row.get("confidence") or 0) < SHAKY_CONFIDENCE
        add_item(
            # A guess the detector was unsure about is already on a
            # client's dashboard as an attack, which outranks cleanup.
            "p1" if shaky else "p2",
            "attack_review",
            # The headline is what tells two detections about the same
            # pair apart; without it the queue shows identical rows.
            f"{row.get('client_name')}: {row.get('title')}",
            f"{row.get('attacker') or 'Unknown'} -> {row.get('target')}, "
            f"{int((row.get('confidence') or 0) * 100)}% confidence"
            + (f", unreviewed for {row['age_days']} day(s)" if row.get("age_days") else "")
            + ".",
            "Confirm it or mark it not an attack; it is being shown to the client either way.",
            article_id=row.get("article_id"),
            watchlist_item_id=row.get("watchlist_item_id"),
            url=row.get("url"),
        )

    entity_quality = entity_quality_report(limit=500, db=db, _=user)
    for entity in entity_quality.get("examples", [])[:limit]:
        reasons = entity.get("reasons", [])
        add_item(
            "p2",
            "entity_quality",
            f"{entity.get('name')}",
            f"{entity.get('total_mentions', 0)} mentions; reasons: {', '.join(reasons) if reasons else 'needs review'}.",
            "Approve important real entities, merge duplicates, or hide noisy words.",
            entity_id=entity.get("id"),
            entity_type=entity.get("entity_type"),
        )

    priority_order = {"p0": 0, "p1": 1, "p2": 2}
    return sorted(
        items,
        key=lambda item: (
            priority_order.get(item.get("priority"), 9),
            item.get("area", ""),
            item.get("title", ""),
        ),
    )[:limit]


def _source_config_validation_row(source_config: dict, db_source: Optional[Source]) -> dict:
    scraper = source_config.get("scraper") or {}
    selectors = scraper.get("selectors") or {}
    rss_feeds = source_config.get("rss_feeds") or []
    rss_enabled = bool(source_config.get("rss_enabled", True)) and bool(rss_feeds)
    scraper_enabled = bool(scraper.get("enabled"))
    active = bool(source_config.get("is_active", True))
    issues = []

    def add_issue(severity: str, field: str, message: str, suggested_fix: str) -> None:
        issues.append({
            "severity": severity,
            "field": field,
            "message": message,
            "suggested_fix": suggested_fix,
        })

    name = source_config.get("name") or ""
    url = source_config.get("url") or ""
    if not name:
        add_issue("critical", "name", "Source is missing a name.", "Add a stable source name in YAML.")
    if not url:
        add_issue("critical", "url", "Source is missing a homepage URL.", "Add the public source homepage URL.")
    elif urlparse(url).scheme not in {"http", "https"}:
        add_issue("critical", "url", "Source URL is not HTTP/HTTPS.", "Use a full https:// URL.")
    if source_config.get("language") not in {"mk", "sq", "en", "sr", "bg", "el"}:
        add_issue("warning", "language", "Language is missing or uncommon.", "Set a language code such as mk, sq, or en.")
    if source_config.get("source_type") in {None, "", "unknown"}:
        add_issue("warning", "source_type", "Source type is not set.", "Classify as news, wire, government, blog, investigative, etc.")
    reliability = source_config.get("reliability_score")
    if reliability is None:
        add_issue("warning", "reliability_score", "Reliability score is missing.", "Set an initial 0.0-1.0 reliability score.")
    elif not isinstance(reliability, (int, float)) or not 0 <= reliability <= 1:
        add_issue("critical", "reliability_score", "Reliability score is outside 0.0-1.0.", "Use a decimal between 0 and 1.")
    if active and not rss_enabled and not scraper_enabled:
        add_issue("critical", "ingestion", "Neither RSS nor scraper is enabled.", "Enable RSS, scraper, or intentionally disable the source.")
    if active and source_config.get("rss_enabled", True) and not rss_feeds:
        add_issue("warning", "rss_feeds", "RSS is enabled but no feeds are configured.", "Add feed URLs or set rss_enabled: false.")
    for index, feed in enumerate(rss_feeds):
        feed_url = feed.get("url") if isinstance(feed, dict) else None
        if not feed_url:
            add_issue("critical", f"rss_feeds[{index}].url", "RSS feed is missing a URL.", "Add the feed URL.")
        elif urlparse(feed_url).scheme not in {"http", "https"}:
            add_issue("critical", f"rss_feeds[{index}].url", "RSS feed URL is not HTTP/HTTPS.", "Use a full https:// feed URL.")
    if scraper_enabled:
        if not scraper.get("listing_urls"):
            add_issue("critical", "scraper.listing_urls", "Scraper has no listing pages.", "Add at least one listing URL.")
        if not scraper.get("article_link_selectors"):
            add_issue("critical", "scraper.article_link_selectors", "Scraper has no article link selectors.", "Add selectors for article links.")
        if not scraper.get("include_url_patterns"):
            add_issue("warning", "scraper.include_url_patterns", "Scraper has no include URL patterns.", "Add source-specific patterns to reduce bad links.")
        if not selectors.get("title"):
            add_issue("critical", "scraper.selectors.title", "Title selector is missing.", "Add h1 or og:title selector.")
        if not selectors.get("body"):
            add_issue("critical", "scraper.selectors.body", "Body selector is missing.", "Add article/body content selector.")
        if not selectors.get("date"):
            add_issue("warning", "scraper.selectors.date", "Date selector is missing.", "Add time or article:published_time selector.")
        if not selectors.get("image"):
            add_issue("warning", "scraper.selectors.image", "Image selector is missing.", "Add og:image selector where available.")
        if not scraper.get("min_word_count"):
            add_issue("warning", "scraper.min_word_count", "Minimum word count is missing.", "Set min_word_count to avoid thin/non-article pages.")
    if not db_source:
        add_issue("warning", "database", "Source exists in YAML but is not present in the database.", "Run setup/seed or sync source config.")

    critical_count = len([issue for issue in issues if issue["severity"] == "critical"])
    warning_count = len([issue for issue in issues if issue["severity"] == "warning"])
    if not active:
        status = "disabled"
    elif critical_count:
        status = "critical"
    elif warning_count:
        status = "warning"
    else:
        status = "healthy"

    return {
        "source_name": name,
        "source_url": url,
        "db_source_id": db_source.id if db_source else None,
        "active": active,
        "rss_enabled": rss_enabled,
        "rss_feed_count": len(rss_feeds),
        "scraper_enabled": scraper_enabled,
        "listing_url_count": len(scraper.get("listing_urls") or []),
        "selector_count": len([value for value in selectors.values() if value]),
        "critical_count": critical_count,
        "warning_count": warning_count,
        "status": status,
        "issues": issues,
    }


def _scraper_preflight_result(source_config: dict, max_articles: int = 3) -> dict:
    scraper_cfg = source_config.get("scraper") or {}
    row = {
        "source_name": source_config.get("name"),
        "source_url": source_config.get("url"),
        "scraper_enabled": bool(scraper_cfg.get("enabled")),
        "rss_enabled": bool(source_config.get("rss_enabled", True)) and bool(source_config.get("rss_feeds")),
        "discovered_urls": 0,
        "success_count": 0,
        "failed_count": 0,
        "average_word_count": 0,
        "minimum_average_word_count": int(scraper_cfg.get("preflight_min_average_words", 100)),
        "published_date_count": 0,
        "author_count": 0,
        "image_count": 0,
        "status": "disabled" if not scraper_cfg.get("enabled") else "unknown",
        "error_sample": None,
        "sample_urls": [],
        "failed_urls": [],
        "failure_details": [],
        "min_word_count": 0,
        "max_word_count": 0,
        "suggested_fix": "Enable scraper or rely on RSS for this source.",
    }
    if not scraper_cfg.get("enabled"):
        return row

    scraper = ArticleScraper(delay_seconds=0, max_articles_per_source=max_articles)
    try:
        urls = scraper.discover_article_urls(source_config)
        row["discovered_urls"] = len(urls)
        row["sample_urls"] = urls[:max_articles]
        word_counts = []
        for url in urls[:max_articles]:
            result = scraper.scrape_article(url, scraper_cfg)
            if result.success:
                row["success_count"] += 1
                word_counts.append(result.word_count)
                row["published_date_count"] += int(result.published_at is not None)
                row["author_count"] += int(bool(result.author))
                row["image_count"] += int(bool(result.image_url))
            else:
                row["failed_count"] += 1
                row["error_sample"] = row["error_sample"] or result.error
                row["failed_urls"].append(url)
                row["failure_details"].append({
                    "url": url,
                    "error": result.error,
                    "title": result.title,
                    "word_count": result.word_count,
                })
        if word_counts:
            row["average_word_count"] = round(sum(word_counts) / len(word_counts), 1)
            row["min_word_count"] = min(word_counts)
            row["max_word_count"] = max(word_counts)
        row["status"] = _scraper_preflight_status(row)
        row["suggested_fix"] = _scraper_preflight_fix(row)
        return row
    except Exception as exc:
        row["status"] = "error"
        row["error_sample"] = str(exc)
        row["suggested_fix"] = "Open the source manually and check if requests are blocked or selectors changed."
        return row
    finally:
        scraper.close()


def _scraper_preflight_status(row: dict) -> str:
    if row["discovered_urls"] == 0:
        return "no_links"
    if row["success_count"] == 0:
        return "failing"
    checked = row["success_count"] + row["failed_count"]
    failure_rate = row["failed_count"] / checked if checked else 0
    if row["failed_count"] > row["success_count"] or failure_rate >= 0.25:
        return "degraded"
    if row["published_date_count"] < row["success_count"]:
        return "degraded"
    if (
        row["average_word_count"]
        and row["average_word_count"] < row.get("minimum_average_word_count", 100)
    ):
        return "degraded"
    return "healthy"


def _scraper_preflight_fix(row: dict) -> str:
    if row["status"] == "no_links":
        return "Check listing URL, include URL patterns, and article link selectors."
    if row["status"] == "failing":
        return "Discovered links but extraction failed; check title/body/date selectors and blocking."
    if row["status"] == "degraded":
        if row.get("published_date_count", 0) < row.get("success_count", 0):
            return "Publication dates are missing; update the date selector before trusting scheduled ingestion."
        if (
            row.get("average_word_count", 0)
            and row["average_word_count"] < row.get("minimum_average_word_count", 100)
        ):
            return "Extraction works but content is thin; tighten URL filters or improve the body selector."
        return "Some articles extract and some fail; tighten URL filters or add fallback selectors."
    return "Scraper preflight looks usable."


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        120_000,
    ).hex()
    return f"pbkdf2_sha256$120000${salt}${digest}"


def _verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, iterations, salt, expected = password_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            int(iterations),
        ).hex()
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _get_incident_or_404(
    db: Session,
    client_id: int,
    incident_id: int,
) -> ClientIncident:
    incident = (
        db.query(ClientIncident)
        .filter(
            ClientIncident.client_id == client_id,
            ClientIncident.id == incident_id,
        )
        .first()
    )
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


def _plan_limits(plan: SubscriptionPlan) -> dict:
    """The starter bundle a plan grants, in the shape the old matrix had.

    Kept because the usage endpoint and its response schema speak this
    shape, and because a client with no grant rows is still on their
    plan. The allowance itself now comes from src.billing.entitlements,
    which is what a grant can override.
    """
    bundle = entitlements.plan_bundle(plan)
    limits = {
        name: bundle.get(name, 0)
        for name, feature in entitlements.FEATURES.items()
        if feature.kind in (
            entitlements.FeatureKind.STOCK,
            entitlements.FeatureKind.CEILING,
            entitlements.FeatureKind.FLOW,
        )
    }
    features = {
        name: bool(bundle.get(name, 0))
        for name, feature in entitlements.FEATURES.items()
        if feature.kind is entitlements.FeatureKind.SWITCH
    }
    return {"limits": limits, "features": features}


def _plan_usage(db: Session, client_id: int) -> dict:
    """Live counts for the stock features, plus the one extra the
    dashboard shows."""
    counts = {
        name: feature.count_rows(db, client_id)
        for name, feature in entitlements.FEATURES.items()
        if feature.kind is entitlements.FeatureKind.STOCK
    }
    counts["open_incidents"] = (
        db.query(ClientIncident)
        .filter(
            ClientIncident.client_id == client_id,
            ClientIncident.status != IncidentStatus.CLOSED,
        )
        .count()
    )
    return counts


def _enforce_plan_limit(db: Session, client: Client, limit_name: str):
    """Refuse when the client has no allowance left. Records nothing."""
    entitlements.check(db, client, limit_name)


def _enforce_plan_feature(db: Session, client: Client, feature_name: str):
    """Refuse when the client's plan or grants do not include this."""
    entitlements.check(db, client, feature_name)


#: What each gated feature would put in the client's mouth, said plainly
#: enough that an operator reading the refusal knows what they are being
#: asked to authorise.
SPEAKS_AS_CLIENT = {
    "response_draft": "a public response written in this account's name",
    "press_brief": "a press-conference briefing prepared as this account",
}


def _require_verified_identity(client: Client, feature_name: str) -> None:
    """Refuse to speak as a client nobody has established the identity of.

    Anyone may watch anyone: coverage of a public figure is public, and a
    party's opponent desk is exactly one account watching another. The
    line is not watching, it is *being*. The response pack opens "We have
    seen the recent claims concerning X" and the press brief is prepared
    for X to stand behind; both export to PDF. Before this check an
    account whose name on file was "Some Stranger" could put a watchlist
    item on a sitting party leader and get four first-person drafts
    speaking for him, and a PDF of them, in one request.

    The check is on the client, not on the user making the call, because
    an analyst generating the draft on the account's behalf produces the
    same document.
    """
    if client.identity_verified_at is not None:
        return
    raise HTTPException(status_code=403, detail={
        "reason": "identity_not_verified",
        "feature": feature_name,
        "message": (
            f"This account is not verified as {client.name}, so it cannot "
            f"generate {SPEAKS_AS_CLIENT.get(feature_name, 'content in its name')}. "
            "Monitoring and analysis are unaffected. An operator records "
            "verification after an email from the institution's own domain, "
            "a phone call, or a letter."
        ),
        "client_id": client.id,
        "client_name": client.name,
    })


def _seed_incident_evidence_from_articles(
    db: Session,
    incident: ClientIncident,
    article_ids: list[int],
):
    """Create evidence rows from source articles saved with a case."""
    if not article_ids:
        return
    articles = (
        db.query(Article)
        .filter(Article.id.in_(article_ids))
        .all()
    )
    for article in articles:
        db.add(ClientIncidentEvidence(
            incident_id=incident.id,
            article_id=article.id,
            url=article.url,
            title=article.title,
            source_name=article.source.name if article.source else None,
            evidence_type=article.ingestion_method or "article",
            published_at=article.published_at,
            content_hash=article.content_hash,
            notes="Seeded from response pack source trail.",
        ))


def _invalidate_client_dashboard_cache(db: Session, client_id: int) -> None:
    db.query(ClientDashboardCache).filter(
        ClientDashboardCache.client_id == client_id
    ).delete(synchronize_session=False)


def _store_client_dashboard_cache(
    db: Session,
    client_id: int,
    days: int,
    response: ClientDashboardResponse,
    generated_at: datetime.datetime,
) -> None:
    expires_at = generated_at + datetime.timedelta(
        seconds=max(30, settings.client_dashboard_cache_seconds)
    )
    payload = jsonable_encoder(response)
    cached = (
        db.query(ClientDashboardCache)
        .filter(
            ClientDashboardCache.client_id == client_id,
            ClientDashboardCache.period_days == days,
        )
        .first()
    )
    if cached:
        cached.payload = payload
        cached.generated_at = generated_at
        cached.expires_at = expires_at
    else:
        db.add(ClientDashboardCache(
            client_id=client_id,
            period_days=days,
            payload=payload,
            generated_at=generated_at,
            expires_at=expires_at,
        ))
    db.commit()


def _dedupe_watchlist_items(
    items: list[ClientWatchlistItem],
) -> list[ClientWatchlistItem]:
    """Collapse repeated setup rows without mutating the client's stored configuration."""
    unique = []
    seen = set()
    for item in items:
        key = (
            item.item_type.value if hasattr(item.item_type, "value") else str(item.item_type),
            (item.label or item.value or "").strip().casefold(),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _party_briefing_articles(
    db: Session,
    client: Client,
    topic: str,
    requirements: Optional[str],
    watchlist: list[ClientWatchlistItem],
    date_from: datetime.datetime,
    date_to: datetime.datetime,
    limit: int,
) -> list[tuple[Article, Optional[float], int]]:
    """Find coverage for a party briefing topic and optional watchlist context."""
    date_column = func.coalesce(
        Article.published_at, Article.fetched_at, Article.ingested_at
    )
    query = (
        db.query(Article)
        .join(Source, Source.id == Article.source_id)
        .filter(Source.country_code == client.country_code)
        .filter(date_column >= date_from)
        .filter(date_column <= date_to)
    )

    terms = briefing_terms(topic, requirements)
    conditions = []
    text_condition = article_text_match(db, terms)
    if text_condition is not None:
        conditions.append(text_condition)

    entity_ids = [
        item.entity_id for item in watchlist
        if item.entity_id and item.priority <= 2
    ]
    if entity_ids:
        mentioned_articles = select(EntityMention.article_id).where(
            EntityMention.entity_id.in_(entity_ids)
        )
        conditions.append(Article.id.in_(mentioned_articles))

    if not conditions:
        return []

    articles = (
        query.filter(or_(*conditions))
        .order_by(date_column.desc())
        .limit(limit * 2)
        .all()
    )
    articles = [article for article in articles if is_client_usable_article(article)][:limit]
    return [(article, _article_average_sentiment(article), 1) for article in articles]


def _article_average_sentiment(article: Article) -> Optional[float]:
    scores = [
        mention.sentiment_score for mention in article.entity_mentions
        if mention.sentiment_score is not None
    ]
    if not scores:
        return None
    return sum(scores) / len(scores)


def _build_party_coverage_summary(
    topic: str,
    objective: Optional[str],
    articles: list[Article],
    source_count: int,
    date_from: datetime.datetime,
    date_to: datetime.datetime,
) -> str:
    if not articles:
        return (
            f"No stored coverage matched '{topic}' between "
            f"{date_from.strftime('%Y-%m-%d')} and {date_to.strftime('%Y-%m-%d')}. "
            "Use broader keywords or ingest more sources before relying on this briefing."
        )
    latest = articles[0].published_at or articles[0].fetched_at or articles[0].ingested_at
    objective_text = f" The stated objective is: {objective}." if objective else ""
    return (
        f"Found {len(articles)} relevant items across {source_count} sources for '{topic}'. "
        f"The latest matched item is dated {latest.strftime('%Y-%m-%d') if latest else 'unknown date'}. "
        "Use the strongest sourced examples below, avoid overclaiming beyond the article trail, "
        "and separate political argument from factual/legal assertions."
        f"{objective_text}"
    )


def _build_party_talking_points(
    topic: str,
    objective: Optional[str],
    requirements: Optional[str],
    articles: list[Article],
    attack_categories: dict,
) -> list[str]:
    if not articles:
        return [
            f"Open by stating the party position on {topic} in one clear sentence.",
            "Acknowledge that the available database has limited stored coverage for this exact query.",
            "Use verified party documents or official records before making specific factual claims.",
        ]

    top_sources = []
    for article in articles[:5]:
        source_name = article.source.name if article.source else "Unknown"
        if source_name not in top_sources:
            top_sources.append(source_name)

    points = [
        f"Start with the core frame: {objective or f'the party position on {topic}'}.".strip(),
        f"Ground the statement in the coverage trail: {len(articles)} matched items from {len(top_sources)}+ visible source names.",
        f"Mention the most recent development first: {articles[0].title}",
        "Use dates and source attribution when making factual claims.",
    ]
    if requirements:
        points.append(f"Address the requested angle directly: {requirements}")
    if attack_categories:
        categories = ", ".join(category.replace("_", " ") for category in attack_categories)
        points.append(f"Prepare a calm rebuttal for likely attack themes: {categories}.")
    points.append("Close with the next concrete action the party wants institutions or the public to take.")
    return points[:7]


def _opponent_coverage(articles: list[Article], names: list[str]) -> list[dict]:
    """The articles where a named opponent actually appears.

    Only one entry per opponent: the most recent piece that mentions them.
    A speaker rehearses "how do you answer X", not every time X was
    quoted, and the citation is there to open if they want the rest.
    """
    found: dict[str, dict] = {}
    for article in sorted(
        articles,
        key=lambda a: a.published_at or a.fetched_at or a.ingested_at or datetime.datetime.min,
        reverse=True,
    ):
        haystack = f"{article.title or ''} {article.content or ''}".casefold()
        for name in names:
            cleaned = (name or "").strip()
            if not cleaned or cleaned in found:
                continue
            if cleaned.casefold() in haystack:
                found[cleaned] = {
                    "name": cleaned,
                    "claim": article.title,
                    "source_name": article.source.name if article.source else "Unknown",
                    "url": article.url,
                }
    return list(found.values())


def _party_evidence_buckets(db: Session, articles: list[Article]) -> dict:
    """Split the coverage into what may be asserted and what may not.

    Three outlets carrying one story is not three confirmations. This
    counted distinct source ids among articles sharing a headline and
    called anything above one a verified fact, so a burst -- three
    portals running the same accusation inside half an hour -- arrived
    at a spokesperson's lectern under the strongest word this product
    uses. The timing test the citations already apply decides it here
    too: outlets spread beyond the independence gap corroborate each
    other, outlets inside it are one story and get their own bucket.
    """
    # Which articles are one story. Grouping on the first twelve words
    # of the headline only ever matched a syndicated copy: two
    # newsrooms write two headlines, so every real burst arrived here
    # as a pile of single-source items and the two buckets above it
    # stayed empty. The product already decides this properly, in the
    # story clusters the verification desk and the reader digest both
    # read, so this reads them too and keeps the headline key only for
    # articles no cluster has reached yet.
    reach = story_reach(db, articles)

    def key_of(article: Article) -> str:
        cluster = (reach.get(article.id) or {}).get("cluster_id")
        if cluster is not None:
            return f"cluster:{cluster}"
        return " ".join((article.title or "").lower().split()[:12])

    by_title: dict[str, list[Article]] = {}
    for article in articles:
        by_title.setdefault(key_of(article), []).append(article)

    # The timing test lives in verification.py; this held a third
    # copy of it.
    verified = []
    one_story = []
    single_source = []
    for article in articles:
        group = by_title.get(key_of(article), [])
        source_count = len({candidate.source_id for candidate in group})
        item = build_evidence_brief([article], limit=1)[0]
        item["source_count"] = max(1, source_count)
        if source_count < 2:
            item["validation_status"] = "single_source"
            single_source.append(item)
        elif independently_carried(group):
            item["validation_status"] = "multi_source"
            verified.append(item)
        else:
            item["validation_status"] = "same_moment"
            item["corroboration_note"] = (
                f"{source_count} outlets carried this within "
                f"{INDEPENDENT_GAP_MINUTES} minutes of each other. That is one story "
                "reaching several desks, not several outlets confirming it."
            )
            one_story.append(item)
    return {
        "verified_facts": verified[:6],
        "one_story_claims": one_story[:6],
        "single_source_claims": single_source[:8],
    }


def _party_do_not_say_unless_verified(
    articles: list[Article],
    legal_context: list[dict],
    requirements: Optional[str],
) -> list[str]:
    warnings = [
        "Do not say someone committed a crime unless there is an official proceeding, decision, or verified legal document.",
        "Do not present article headlines as independent proof; say what the source reported and cite the URL.",
        "Do not use exact numbers, dates, or names without checking the original source.",
    ]
    if len({article.source_id for article in articles}) <= 1 and articles:
        warnings.append("Do not frame this as broadly confirmed; current coverage is single-source.")
    if requirements:
        warnings.append(f"Do not claim the requested angle is proven until documents support it: {requirements}")
    if not legal_context:
        warnings.append("Do not cite Macedonian law as supporting the position until legal references are verified.")
    return warnings


def _chat_confidence_level(
    *,
    source_count: int,
    article_count: int,
    query_coverage: float,
    answered_from_scope: bool,
) -> str:
    """How much of this answer rests on what the client actually asked.

    An answer the question's own words did not reach is the client's
    recent coverage, chosen by their watchlist. That is often the best
    available answer -- "Што е кажано за мене оваа недела?" has no
    searchable subject in it at all -- but it is not an answer to the
    words that were typed, and calling it "high" told a client their
    question had been understood when it had not.
    """
    if source_count >= 3 and article_count >= 6 and query_coverage >= 0.35:
        return "medium" if answered_from_scope else "high"
    if article_count and query_coverage >= 0.15:
        return "medium"
    return "low"


def _build_client_chat_response(
    db: Session,
    client: Client,
    watchlist: list[ClientWatchlistItem],
    question: str,
    mode: str,
    since: datetime.datetime,
    allow_wider_context: bool,
    requested_wider_context: bool,
    conversation_history: list[dict],
    requested_days: int,
    effective_days: int,
) -> dict:
    """Answer client questions from permitted stored data with source citations."""
    clean_question = " ".join(question.strip().split())
    detected_mode = _client_chat_mode(clean_question, mode)
    retrieval_question = _chat_retrieval_query(clean_question, conversation_history)
    # Two reads, because one cannot do both jobs. The first is the
    # client's newest coverage, which is what "what is being said about
    # me" means and what the dashboard shows. The second is the same
    # permitted scope narrowed to the words of the question, which is
    # the only way anything older than the newest hundred and twenty
    # articles can be reached at all: on this corpus a party war room
    # matched 744 articles in its thirty-day window, and the newest
    # hundred and twenty of them spanned under three hours.
    base_articles = matching_watchlist_articles(db, client, watchlist, since, limit=120)
    question_words = list(query_terms(retrieval_question))
    if question_words:
        already = {article.id for article in base_articles}
        base_articles = base_articles + [
            article for article in matching_watchlist_articles(
                db, client, watchlist, since, limit=120,
                also_matching=question_words,
            )
            if article.id not in already
        ]
    candidate_articles = list(base_articles)

    if allow_wider_context:
        wider_articles = _search_articles_for_question(
            db, client.country_code, retrieval_question, since, limit=60
        )
        by_id = {article.id: article for article in candidate_articles}
        for article in wider_articles:
            by_id.setdefault(article.id, article)
        candidate_articles = list(by_id.values())

    retrieval = _retrieve_chat_articles(
        retrieval_question,
        candidate_articles,
        limit=16 if allow_wider_context else 12,
    )
    # A question asked inside a client's own workspace is about that
    # client. When wider context is off, the candidate pool is already
    # nothing but their matched articles, so widening the query with
    # their own watchlist terms cannot reach anything they may not
    # see -- and without it, two of the four prompts this workspace
    # offers as buttons ("Which portals are spreading this?", "What
    # can I safely say in response?") abstained and told the client
    # there was no coverage about them, beside a panel counting ten
    # mentions. The marker test stays for the wider-context case,
    # where pulling the persona into an unrelated search would skew
    # it.
    answered_from_scope = False
    # What the question itself could not reach, kept before the retry
    # widens it. After the retry these are the watchlist's words, not
    # the client's question, and reporting those tells them their own
    # watchlist has gaps when they asked about something else.
    question_missing = retrieval.missing_terms
    question_not_together = retrieval.unmatched_together
    question_did_not_narrow = retrieval.did_not_narrow
    # When the question's own words reached nothing, ask again in the
    # client's terms -- but only in the terms of the thing they asked
    # about.
    #
    # Three cases, and they want different answers. "Што е кажано за
    # мене оваа недела?" names nothing at all, so the whole watchlist
    # is the subject. "Кои портали го движат personal attack signals?"
    # names a watchlist item by its stored English label, which appears
    # in no Macedonian article; the item's own value -- оставка,
    # скандал, напад -- is what the client is actually monitored for,
    # and that is the retry. "Што пишуваат за земјотресот во Скопје?"
    # names something else entirely, and widening there answers a
    # question nobody asked with somebody else's coverage.
    #
    # The third case used to be indistinguishable from the second, so
    # Граѓански Фронт -- a watchlist item with no coverage at all in
    # the window -- was answered with eight articles about road tunnels
    # and pension reform, under the client's own question.
    if retrieval.abstained and (
        not allow_wider_context or _chat_uses_scope_context(clean_question)
    ):
        asked_about = clean_question.casefold()
        named = [
            item for item in watchlist
            if item.label and item.label.strip()
            and item.label.strip().casefold() in asked_about
        ]
        if named:
            widen_with = named
        elif not retrieval.query_terms or _chat_uses_scope_context(clean_question):
            # Either the question held nothing to search for, or it was
            # about this client -- "Who is criticizing me and why?" has
            # one searchable word in it, and no article in a Macedonian
            # corpus contains the English "criticizing". A question
            # about the client is answered from the client's scope; a
            # question about an earthquake is not.
            widen_with = [
                item for item in watchlist[:4]
                if item.item_type in (
                    WatchlistItemType.ENTITY,
                    WatchlistItemType.KEYWORD,
                    WatchlistItemType.TOPIC,
                )
            ]
        else:
            widen_with = []
        scope_terms = " ".join(
            term for item in widen_with if item.value
            for term in watchlist_terms(item.value)
        )
        if scope_terms:
            widened = _retrieve_chat_articles(
                f"{retrieval_question} {scope_terms}",
                candidate_articles,
                limit=16 if allow_wider_context else 12,
            )
            answered_from_scope = not widened.abstained
            retrieval = widened
    source_articles = [
        item.document.metadata["article"]
        for item in retrieval.results
    ]
    retrieval_diagnostics = retrieval.diagnostics()

    risk_items = _build_watchlist_risk_items(db, watchlist, since)
    source_counts = _article_source_counts(source_articles)
    matched_entities = _top_entities_for_articles(db, source_articles)
    citations = build_citation_pack(build_evidence_brief(source_articles, limit=8))
    retrieval_by_id = {
        item.document.document_id: item.diagnostics()
        for item in retrieval.results
    }
    for citation in citations:
        diagnostics = retrieval_by_id.get(citation.get("article_id"), {})
        citation["retrieval_score"] = diagnostics.get("score")
        citation["query_coverage"] = diagnostics.get("query_coverage")
        citation["matched_terms"] = diagnostics.get("matched_terms", [])
    verification = None
    if detected_mode == "verification":
        if does_own_reporting(client):
            verification = _verification_desk_for(
                db, client, watchlist, since, effective_days
            )
        else:
            # The desk endpoint is restricted to clients who publish
            # their own reporting; the chat must not be a way round
            # that. But "which of these rests on one outlet" is a fair
            # question for anyone -- an agency is told, in its own
            # do-not-say list, not to present single-source items as
            # confirmed -- and it is answerable from the spread
            # already on each risk item, without the story clusters
            # the desk is built from.
            detected_mode = "single_source"
    triage = None
    if detected_mode == "accounts":
        if runs_an_agency_desk(client):
            triage = build_agency_triage(
                db, watchlist, _build_watchlist_risk_items(
                    db, watchlist, since, include_quiet=True,
                ), since, effective_days,
            )
        else:
            # One subject, not a book of accounts: "what needs
            # attention" is the risk list, which research mode reads.
            detected_mode = "research"
    changes = None
    if detected_mode == "change":
        changes = _window_change_rows(db, watchlist, since, effective_days)
    precedent_result = None
    office_result = None
    history_subject_missing = False
    if detected_mode == "history":
        entity_row = _chat_history_subject(
            db, client, watchlist, matched_entities, question=clean_question,
        )
        if entity_row is None:
            # A fair question with no name to ask it about. Falling
            # through to research answers it with whatever the lexical
            # retriever returns for "has this come up before", which on
            # a real corpus was a Formula One story.
            history_subject_missing = True
        else:
            # What office this person held, when the archive knows.
            # The owner's example turns on it: an allegation about
            # something somebody did in an institution is a different
            # thing when the product can say they ran it.
            office_result = offices.office_summary(db, entity_row.id)
            precedent_result = precedent.search(
                db,
                entity=entity_row,
                subject=clean_question,
                # Only what the question asked about. Borrowing the
                # current coverage's categories answered "has this come
                # up before?" as though it had said "for corruption",
                # and then reported nothing when no earlier episode
                # carried that word.
                categories=detect_attack_categories(clean_question),
                # Separated from today's story by precedent.MIN_GAP_DAYS
                # rather than by the whole client window: with a 30-day
                # window every episode in a one-month archive counted as
                # current coverage and the answer was always "nothing
                # stored". One news cycle is the gap that matters.
            )
    legal_context = []
    if detected_mode == "response_help" or claim_has_legal_trigger(clean_question):
        legal_context = macedonian_legal_context(
            db,
            client.country_code,
            clean_question,
            None,
        )
        legal_context = [
            {**item, "label": f"L{index}"}
            for index, item in enumerate(legal_context[:5], start=1)
        ]
    if history_subject_missing:
        # The answer says there is no name on this account to look a
        # history up for, and said it beside eight citations -- which
        # reads as the history. Nothing retrieved for a question that
        # named nothing belongs under it.
        source_articles = []
        citations = []
    summary_lines = _chat_article_summaries(source_articles[:5], citations)
    restrictions = [
        "Client answers are limited to this client's configured watchlist, own persona, and permitted sources.",
        "Original URLs should be opened before public use.",
    ]
    # Said where the client reads what an answer does not cover. Without
    # it the only sign that the product has never seen the thing they
    # asked about is its absence from eight citations they did not read
    # closely.
    if question_missing:
        restrictions.append(
            "No stored article in this scope contains: "
            + ", ".join(question_missing)
            + "."
        )
    elif question_did_not_narrow:
        restrictions.append(
            "Every word of this question appears across most of this "
            "client's coverage, so the reports below are that coverage "
            "rather than an answer narrowed to the question."
        )
    elif question_not_together:
        restrictions.append(
            "No stored article in this scope contains "
            + " and ".join(question_not_together)
            + " together; the reports below carry some of those words, "
            "not the subject they name."
        )
    if requested_wider_context and not allow_wider_context:
        restrictions.append("Wider cross-client/platform context was requested but not allowed for this account.")
    if allow_wider_context:
        restrictions.append("Admin/analyst wider context is enabled for this answer.")
    if effective_days < requested_days:
        restrictions.append(
            f"The requested {requested_days}-day window was limited to {effective_days} days by this client's plan."
        )

    answer = _client_chat_answer(
        client=client,
        question=clean_question,
        mode=detected_mode,
        articles=source_articles,
        risk_items=risk_items,
        source_counts=source_counts,
        matched_entities=matched_entities,
        citations=citations,
        legal_context=legal_context,
        days=effective_days,
        verification=verification,
        triage=triage,
        changes=changes,
        precedent_result=precedent_result,
        history_subject_missing=history_subject_missing,
        office_result=office_result,
    )
    claims = _client_chat_claims(citations, legal_context)
    suggested_actions = _client_chat_actions(
        mode=detected_mode,
        articles=source_articles,
        risk_items=risk_items,
        source_counts=source_counts,
    )
    mean_query_coverage = (
        sum(item.query_coverage for item in retrieval.results[:8])
        / min(8, len(retrieval.results))
        if retrieval.results else 0.0
    )
    confidence = {
        "level": _chat_confidence_level(
            source_count=len(source_counts),
            article_count=len(source_articles),
            query_coverage=mean_query_coverage,
            answered_from_scope=answered_from_scope or question_did_not_narrow,
        ),
        "article_count": len(source_articles),
        "source_count": len(source_counts),
        "risk_item_count": len(risk_items),
        "history_messages_used": len(conversation_history),
        "effective_days": effective_days,
        "mean_query_coverage": round(mean_query_coverage, 4),
        "top_retrieval_score": (
            round(retrieval.results[0].score, 4) if retrieval.results else None
        ),
        "answered_from_scope": answered_from_scope,
        "reason": (
            "The question's own words matched no stored article, so this is "
            "this client's recent coverage of what they are monitored for; "
            "each surfaced report has a citation label."
            if answered_from_scope else
            "Grounded in relevance-ranked stored articles matching the client scope "
            "and question; each surfaced report has a citation label."
        ),
        "retrieval": retrieval_diagnostics,
    }
    return {
        "mode": detected_mode,
        "answer": answer,
        "summary": "\n".join(summary_lines) if summary_lines else "No stored articles matched this question in the permitted scope.",
        "restrictions": restrictions,
        "suggested_actions": suggested_actions,
        "citations": citations,
        "claims": claims,
        # What the product could not answer, said plainly enough for the
        # screen to repeat it. A client who asks about an earthquake in
        # a corpus holding no earthquake should be told that, not shown
        # eight articles about Skopje.
        "unanswered": {
            "missing_terms": list(question_missing),
            "not_together": list(question_not_together),
            "did_not_narrow": question_did_not_narrow,
            "needs_a_subject": history_subject_missing,
        },
        "legal_context": legal_context,
        "source_articles": source_articles,
        "matched_entities": matched_entities,
        "confidence": confidence,
        "retrieval": retrieval_diagnostics,
    }


def _enhance_client_chat_with_ai(
    client: Client,
    question: str,
    response_payload: dict,
    conversation_history: list[dict],
) -> dict:
    """Improve wording with AI only when every factual sentence remains evidence-bound."""
    ai = GroundedAI()
    evidence = []
    for citation in response_payload.get("citations", []):
        evidence.append({
            "label": citation.get("label"),
            "kind": "news_report",
            "source_name": citation.get("source_name"),
            "title": citation.get("title"),
            "claim": citation.get("claim"),
            "published_at": citation.get("published_at"),
            "url": citation.get("url"),
            "reliability_score": citation.get("reliability_score"),
        })
    for legal in response_payload.get("legal_context", []):
        evidence.append({
            "label": legal.get("label"),
            "kind": "legal_research_reference",
            "title": legal.get("title"),
            "guidance": legal.get("guidance"),
            "legal_basis_status": legal.get("legal_basis_status"),
            "requires_lawyer_review": legal.get("requires_lawyer_review", True),
            "source_url": legal.get("source_url"),
        })

    generation = ai.generate_json(
        task=f"Answer this client question: {question}",
        instructions=(
            f"The client is {client.name} ({client.client_type.value}). "
            f"The detected workflow is {response_payload.get('mode')}. "
            "Write a direct, plain-language answer. Distinguish what a source reported "
            "from what is independently established. Use recommendations only in "
            "suggested_actions. Preserve any uncertainty."
        ),
        evidence=evidence,
        history=conversation_history,
    )
    updated = dict(response_payload)
    updated["generation"] = generation.metadata()
    if not generation.accepted:
        return updated

    generated = generation.payload
    updated["answer"] = generated["answer"]
    updated["summary"] = generated["summary"]
    updated["suggested_actions"] = generated["suggested_actions"]
    updated["claims"] = [
        {
            **claim,
            "status": "ai_generated_evidence_bound",
        }
        for claim in generated["claims"]
    ]
    updated["confidence"] = {
        **updated.get("confidence", {}),
        "generation": "production_ai",
        "grounding_validated": True,
    }
    return updated


def _chat_retrieval_query(question: str, history: list[dict]) -> str:
    """Resolve short follow-ups with recent user turns without widening permissions."""
    terms = _chat_question_terms(question)
    follow_up_markers = {
        "it", "that", "this", "they", "them", "there", "those",
        "тоа", "ова", "тие", "нив", "таму", "истото",
    }
    lowered = set(question.lower().split())
    if len(terms) > 5 and not lowered.intersection(follow_up_markers):
        return question
    previous_questions = [
        str(item.get("content", "")).strip()
        for item in history
        if item.get("role") == "user" and str(item.get("content", "")).strip()
    ][-2:]
    return " ".join([*previous_questions, question]).strip()


def _client_chat_claims(citations: list[dict], legal_context: list[dict]) -> list[dict]:
    """Expose exactly what the answer may safely attribute to each reference."""
    claims = [
        {
            "text": f"{item.get('source_name', 'Unknown')} reported: {item.get('claim', 'Untitled item')}",
            "citation_labels": [item.get("label")],
            "status": "source_report",
            "confidence": item.get("reliability_score"),
        }
        for item in citations[:5]
    ]
    for item in legal_context[:3]:
        claims.append({
            "text": item.get("guidance") or item.get("use_for") or item.get("area"),
            "citation_labels": [item.get("label")],
            "status": item.get("legal_basis_status", "legal_review_required"),
            "confidence": item.get("confidence_score"),
            "requires_lawyer_review": item.get("requires_lawyer_review", True),
        })
    return claims


def _country_registry(country_code: str = "mk") -> EntityRegistry:
    """The curated name list, loaded once.

    Reloading a 202-entry YAML on every chat turn is a file read per
    question for a file that changes when somebody edits the repo. The
    cache and the path arithmetic now live in the registry module, so
    the chat, the extractor and the watchlist resolver share one object
    instead of keeping three caches of the same file.
    """
    return load_country_registry(country_code)


def _chat_history_subject(
    db: Session,
    client: Client,
    watchlist: list[ClientWatchlistItem],
    matched_entities: list[dict],
    question: str = "",
) -> Optional[Entity]:
    """The name a history question is about.

    In order: a watchlist item that names an entity outright; a
    watchlist value the registry recognises; the client's own name; and
    only then whatever the retriever matched. The last is the weakest
    and used to be the only one, which is how "Has this come up
    before?" came back about Ferrari -- a question with no content
    words retrieves noise, and the noise then chose the subject.

    Approved entities only. An unreviewed name is one the extractor
    proposed and nobody checked, and a history attached to the wrong
    person is worse than no history.
    """
    for item in watchlist:
        if item.entity_id:
            entity = db.get(Entity, item.entity_id)
            if entity and is_client_publishable_entity(entity):
                return entity

    # Only items that name a subject. A topic or keyword item is a
    # subject *area* -- "EU path and constitutional changes" expands to
    # ЕУ, Европска Унија, уставни измени -- and taking the first
    # registry hit from a bag of those is a guess: a party war room
    # asking "has this come up before" was told the history of the
    # European Union.
    candidates: list[str] = []
    for item in watchlist:
        if item.item_type != WatchlistItemType.ENTITY:
            continue
        candidates.extend(watchlist_terms(item.label, item.value))
    candidates.append(client.name)

    for candidate in candidates:
        canonical = EntityExtractor._canonicalize(candidate)
        if not canonical:
            continue
        entity = (
            db.query(Entity)
            .filter(
                client_publishable_entity_filter(),
                Entity.canonical_name == canonical,
            )
            .first()
        )
        if entity:
            return entity

    # A retrieved entity is only the subject if the question named it.
    # "Has this come up before?" has no content words, so retrieval
    # returns noise and the noise was choosing the subject: on a real
    # corpus a political figure got a history of Ferrari, and a party
    # war room got one of the European Union.
    # The registry knows that "Владата" is the Government. A plain
    # substring check against canonical names does not, so a question
    # asked the way a Macedonian speaker asks it found no subject.
    for match in _country_registry().match(question):
        entity = (
            db.query(Entity)
            .filter(
                client_publishable_entity_filter(),
                Entity.canonical_name == EntityExtractor._canonicalize(
                    match.entity.canonical_name or match.entity.name
                ),
            )
            .first()
        )
        if entity:
            return entity

    asked = EntityExtractor._canonicalize(question)
    named: list[tuple[int, Entity]] = []
    for row in matched_entities:
        entity = db.get(Entity, row["entity_id"]) if row.get("entity_id") else None
        if not entity or not is_client_publishable_entity(entity):
            continue
        canonical = EntityExtractor._canonicalize(entity.name)
        if canonical and canonical in asked:
            named.append((len(canonical), entity))
    # The longest name the question contains. "Влада на Република
    # Северна Македонија" contains "Северна Македонија", so the
    # shorter one matched first and the answer was about the country
    # when the question was about the government.
    if named:
        named.sort(key=lambda pair: pair[0], reverse=True)
        return named[0][1]
    return None


def _client_chat_mode(question: str, requested_mode: str) -> str:
    if requested_mode and requested_mode != "auto":
        return requested_mode
    # Hyphens and slashes read as word separators here. The agency
    # workspace offers "Which stories are single-source risks?" as a
    # button, and "single source" is not a substring of
    # "single-source", so its own button missed its own trigger.
    text_value = re.sub(r"[-/_]+", " ", question.lower())
    attack_terms = [
        "attack", "attacked", "critic", "scandal", "accus",
        "напад", "крити", "обвин", "скандал",
        "sulm", "kritik", "akuz", "skandal",
    ]
    # "mention", not "who mentioned": "Who is mentioning our client the
    # most?" is the agency workspace's own second button and it matched
    # none of these, so the question about which portals are carrying
    # the client was answered with the latest headline.
    # "outlet" alongside "source": the client screen's third button
    # says "Which outlets are driving ...", and with a watchlist label
    # that is not itself about an attack, that button matched nothing
    # in any language and was answered by generic research.
    source_terms = [
        "source", "outlet", "portal", "media", "mention", "where",
        "извор", "портал", "медиум", "спомн", "каде",
        "burim", "përmend", "nxis",
    ]
    # Which of the accounts I look after needs me. An agency's whole
    # job, offered as its first button, and answered with the single
    # most recent article in the database.
    account_terms = [
        "needs attention", "need attention", "which client", "which account",
        "which of our clients", "most urgent", "needs us", "which issue",
    ]
    # What moved since last time. The analyst console's stated primary
    # workflow and its fourth button, answered with the latest article
    # and no comparison of any kind.
    change_terms = [
        "changed", "change since", "since the last", "since last",
        "previous period", "compared", "comparison", "trend",
        "промен", "претходн", "споредб",
        "ndryshim", "krahasim", "krahasuar",
    ]
    # "respon", not "respond": the workspace offers "What can I safely
    # say in response?" as a one-click prompt, and "respond" is not a
    # substring of "response", so its own button fell through to
    # research mode -- where the question's words match no article and
    # the client is told there is no coverage about them, beside a
    # dashboard showing ten mentions.
    response_terms = [
        "respon", "reply", "answer", "statement",
        "одговор", "реакц", "изјава",
        "përgjigj", "reagim", "deklarat",
    ]
    # ...but only when somebody is asking for help with one. "Која е
    # реакцијата на СДСМ за парите за спортот?" is a question about a
    # reaction that happened, and it was answered with advice on how to
    # write one -- while the article carrying SDSM's actual reaction was
    # never cited. The two readings are told apart by who the sentence
    # is about: response help is asked in the first person, about what
    # this client may say.
    asking_for_help = [
        "can i", "can we", "should i", "should we", "what do i", "help me",
        "safe", "safely", "draft", "suggest",
        "можам", "можеме", "смеам", "смееме", "треба да", "да кажам",
        "да кажеме", "да одговорам", "да одговориме", "безбедно", "како да",
        "mund të", "mund te", "duhet të", "duhet te", "si të", "si te",
        "të them", "te them", "sigurt",
    ]
    latest_terms = [
        "latest", "new", "today", "recent",
        "послед", "нов", "денес", "најнов",
        "fundit", "sot", "së fundmi",
    ]
    # Before the others: "what needs independent verification?" contains
    # "new" via "needs"? no -- but it does contain nothing the other
    # lists match, and it used to fall through to generic research
    # while the verification desk on the same screen held the answer.
    verification_terms = [
        "verif", "confirm", "corroborat", "independent", "single source",
        "stand up", "потврд", "провер", "независн",
        "verifik", "konfirm", "pavarur", "një burim",
    ]
    # "Has this come up before?" is one of the four questions the client
    # screen offers, and it used to fall through to research -- a
    # lexical search for the words of the question over recent
    # articles, which is not a search for an earlier occurrence of
    # anything. Checked before `change`, because that list owns
    # "претходн" and a history question must not be answered with a
    # week-on-week comparison.
    history_terms = [
        "before", "history", "historical", "precedent", "previously",
        "in the past", "ever happened", "happened again", "recurring",
        "порано", "историја", "преседан", "досега", "се случило",
        "më parë", "histori", "precedent", "të kaluarën",
    ]
    if any(term in text_value for term in history_terms):
        return "history"
    if any(term in text_value for term in account_terms):
        return "accounts"
    if any(term in text_value for term in verification_terms):
        return "verification"
    if any(term in text_value for term in change_terms):
        return "change"
    if (
        any(term in text_value for term in response_terms)
        and any(term in text_value for term in asking_for_help)
    ):
        return "response_help"
    # Which outlets, before what kind of story. Three of the four
    # one-click prompts are built by pasting a watchlist or risk label
    # into a sentence, and those labels are stored in English: "Кои
    # портали го движат personal attack signals?" is a question about
    # outlets whose subject happens to contain the word "attack". Asked
    # in that order it was answered with an attack timeline. A question
    # naming the kind of answer it wants has said more than a topic word
    # buried in its subject.
    if any(term in text_value for term in source_terms):
        return "sources"
    if any(term in text_value for term in attack_terms):
        return "attacks"
    if any(term in text_value for term in latest_terms):
        return "latest"
    return "research"


def _chat_question_terms(question: str) -> list[str]:
    stopwords = {
        "what", "who", "where", "when", "why", "how", "latest", "about", "please",
        "show", "tell", "me", "the", "and", "for", "with", "that", "this",
        "што", "кој", "каде", "кога", "зошто", "како", "последно", "за", "со",
        "на", "во", "и", "или", "ми", "кажи", "покажи",
        "çfarë", "cilat", "cili", "kush", "ku", "kur", "pse", "si",
        "për", "këtë", "kjo", "një", "dhe", "ose", "mua", "trego",
    }
    words = re.findall(r"[\wА-Яа-яЃѓЌќЅѕЉљЊњЏџ]+", question.lower(), flags=re.UNICODE)
    unique = []
    seen = set()
    for word in words:
        if len(word) < 3 or word in stopwords or word in seen:
            continue
        seen.add(word)
        unique.append(word)
    return unique[:12]


def _article_retrieval_document(article: Article) -> RetrievalDocument:
    """Map a permitted article to the provider-neutral retrieval contract."""
    summary = article.summaries[0].text if article.summaries else ""
    entity_names = tuple(dict.fromkeys(
        mention.entity.name
        for mention in article.entity_mentions
        if mention.entity and is_client_publishable_entity(mention.entity)
    ))
    source = article.source
    return RetrievalDocument(
        document_id=article.id,
        title=article.title or "",
        content=(article.content or "")[:16000],
        summary=summary,
        entity_names=entity_names,
        source_name=source.name if source else article.platform_account_name or "Unknown",
        source_id=article.source_id,
        published_at=article.published_at or article.fetched_at or article.ingested_at,
        reliability_score=source.reliability_score if source else None,
        language=article.language or "",
        metadata={"article": article},
    )


def _retrieve_chat_articles(
    question: str,
    articles: list[Article],
    *,
    limit: int,
) -> RetrievalOutcome:
    """Rank only the articles already admitted by client permission filters."""
    return rank_documents(
        question,
        (_article_retrieval_document(article) for article in articles),
        limit=min(limit, settings.rag_max_evidence),
        minimum_score=settings.rag_minimum_score,
        max_per_source=settings.rag_max_per_source,
    )


def _score_chat_articles(question: str, articles: list[Article]) -> list[Article]:
    """Compatibility wrapper around the production hybrid retriever."""
    outcome = _retrieve_chat_articles(question, articles, limit=len(articles) or 1)
    return [item.document.metadata["article"] for item in outcome.results]


def _chat_uses_scope_context(question: str) -> bool:
    """Allow persona expansion only for clearly scoped dashboard questions."""
    normalized = question.casefold()
    markers = {
        "me", "my", "myself", "mention", "mentions", "coverage", "attack", "attacked",
        "latest", "recent", "today", "мене", "мој", "мои", "спомн", "напад",
        "послед", "најнов", "денес",
    }
    return any(marker in normalized for marker in markers)

def _search_articles_for_question(
    db: Session,
    country_code: str,
    question: str,
    since: datetime.datetime,
    limit: int,
) -> list[Article]:
    terms = _chat_question_terms(question)
    if not terms:
        return []
    date_column = func.coalesce(Article.published_at, Article.fetched_at, Article.ingested_at)
    condition = article_text_match(db, terms[:6])
    if condition is None:
        return []
    rows = (
        db.query(Article)
        .join(Source, Source.id == Article.source_id)
        .filter(Source.country_code == country_code)
        .filter(active_article_filter())
        .filter(date_column >= since)
        .filter(condition)
        .order_by(date_column.desc())
        .limit(limit * 2)
        .all()
    )
    return [article for article in rows if is_client_usable_article(article)][:limit]


def _article_source_counts(articles: list[Article]) -> list[dict]:
    counts: dict[str, dict] = {}
    for article in articles:
        source_name = article.source.name if article.source else article.platform_account_name or "Unknown"
        current = counts.setdefault(source_name, {
            "source_name": source_name,
            "article_count": 0,
            "latest_at": None,
            "reliability_score": article.source.reliability_score if article.source else None,
        })
        current["article_count"] += 1
        article_date = article.published_at or article.fetched_at or article.ingested_at
        if article_date and (current["latest_at"] is None or article_date > current["latest_at"]):
            current["latest_at"] = article_date
    rows = []
    for item in counts.values():
        rows.append({
            **item,
            "latest_at": item["latest_at"].isoformat() if item["latest_at"] else None,
        })
    return sorted(rows, key=lambda row: (-row["article_count"], row["source_name"]))[:8]


def _top_entities_for_articles(db: Session, articles: list[Article]) -> list[dict]:
    article_ids = [article.id for article in articles]
    if not article_ids:
        return []
    rows = (
        db.query(
            Entity.id,
            Entity.name,
            Entity.entity_type,
            func.sum(EntityMention.mention_count).label("mentions"),
            func.count(func.distinct(EntityMention.article_id)).label("articles"),
        )
        .join(EntityMention, EntityMention.entity_id == Entity.id)
        .filter(EntityMention.article_id.in_(article_ids))
        .filter(client_publishable_entity_filter())
        .group_by(Entity.id, Entity.name, Entity.entity_type)
        .order_by(desc("mentions"))
        .limit(10)
        .all()
    )
    return [
        {
            "entity_id": row.id,
            "name": row.name,
            "entity_type": row.entity_type.value if hasattr(row.entity_type, "value") else str(row.entity_type),
            "mention_count": int(row.mentions or 0),
            "article_count": int(row.articles or 0),
        }
        for row in rows
    ]


def _chat_article_summaries(articles: list[Article], citations: list[dict]) -> list[str]:
    labels = {
        item.get("article_id"): item.get("label")
        for item in citations
    }
    lines = []
    for article in articles:
        summary = ""
        if article.summaries:
            summary = article.summaries[0].text
        elif article.content:
            summary = re.sub(r"\s+", " ", article.content).strip()[:260]
        source_name = article.source.name if article.source else "Unknown"
        date_text = (article.published_at or article.fetched_at or article.ingested_at)
        date_label = date_text.strftime("%Y-%m-%d") if date_text else "no date"
        label = labels.get(article.id)
        prefix = f"[{label}] " if label else ""
        lines.append(f"{prefix}{source_name} ({date_label}): {article.title}. {summary}".strip())
    return lines


def _window_change_rows(
    db: Session,
    watchlist: list[ClientWatchlistItem],
    since: datetime.datetime,
    days: int,
) -> list[dict]:
    """Each tracked subject's coverage now against the window before it.

    The analyst console's stated primary workflow is "compare what
    changed since the previous period" and it offers the question as a
    button. There was no path to an answer, although the agency desk
    had been computing exactly this comparison all along.
    """
    rows = []
    previous_start = since - datetime.timedelta(days=days)
    for item in watchlist:
        current = len(articles_for_watchlist_item(db, item, since))
        previous = len(
            articles_for_watchlist_item(db, item, previous_start, until=since)
        )
        if not current and not previous:
            continue
        rows.append({
            "label": item.label,
            "current": current,
            "previous": previous,
            "delta": current - previous,
        })
    rows.sort(key=lambda row: -abs(row["delta"]))
    return rows


def _change_sentence(row: dict) -> str:
    if not row["previous"]:
        return f"{row['label']}: {row['current']} now, nothing before"
    if not row["current"]:
        return f"{row['label']}: nothing now, {row['previous']} before"
    if row["delta"] > 0:
        return f"{row['label']}: up to {row['current']} from {row['previous']}"
    if row["delta"] < 0:
        return f"{row['label']}: down to {row['current']} from {row['previous']}"
    return f"{row['label']}: {row['current']}, unchanged"


def _client_chat_answer(
    client: Client,
    question: str,
    mode: str,
    articles: list[Article],
    risk_items: list[dict],
    source_counts: list[dict],
    matched_entities: list[dict],
    citations: list[dict],
    legal_context: list[dict],
    days: int = 30,
    verification: Optional[dict] = None,
    triage: Optional[dict] = None,
    changes: Optional[list[dict]] = None,
    precedent_result: Optional[dict] = None,
    history_subject_missing: bool = False,
    office_result: Optional[dict] = None,
) -> str:
    client_label = client.name.replace("Defense Desk", "").strip() or client.name
    # Before the no-coverage guard below: an account going quiet and a
    # watchlist dropping to zero are the answers to these two
    # questions, not a reason to say nothing was found.
    if mode == "accounts" and triage is not None:
        lines = [triage.get("headline") or ""]
        for desk in (triage.get("desks") or [])[:3]:
            lines.append(
                f"{desk['label']} ({desk['status'].replace('_', ' ')}): "
                f"{desk['movement_note']}"
            )
        return " ".join(line for line in lines if line).strip()
    if mode == "history" and history_subject_missing:
        tracked = ", ".join(
            dict.fromkeys(item.get("label") for item in risk_items if item.get("label"))
        )
        return (
            "There is no name on this account to look a history up for. This "
            "account tracks "
            + (tracked or "topics and keywords")
            + ", not a named person or institution, and a history is a history "
            "of somebody. Add the name to the watchlist, or ask about a "
            "specific person by name."
        )
    if mode == "history" and precedent_result is not None:
        lines = []
        # Offices first: who somebody was when a thing happened changes
        # what the earlier coverage means.
        if office_result and office_result["history"]:
            held = [row for row in office_result["history"] if row["started_on"]]
            for row in held[:3]:
                lines.append(
                    f"{precedent_result['entity_name']} held {row['role']} from "
                    f"{row['started_on']}"
                    + (f" to {row['ended_on']}." if row["ended_on"] else " (no end recorded).")
                )
            if office_result["note"]:
                lines.append(office_result["note"])
        lines.append(precedent_result["headline"])
        for episode in precedent_result["episodes"][:4]:
            when = episode["last_published_at"] or episode["first_published_at"] or ""
            about = (
                ", ".join(episode["category_labels"])
                if episode["category_labels"] else "no accusation language detected"
            )
            lines.append(
                f"{when[:10]}: {episode['title']} ({about}). "
                f"{episode['spread']}"
            )
        # The sentence that stops a count being read as a verdict. An
        # archive that cannot see far enough back and an archive with
        # nothing in it look identical in a number.
        lines.append(precedent_result["guidance"])
        if precedent_result["archive"]["note"]:
            lines.append(precedent_result["archive"]["note"])
        return " ".join(line for line in lines if line).strip()
    if mode == "change" and changes is not None:
        if not changes:
            return (
                f"Nothing on this watchlist was covered in the last {days} days "
                f"or in the {days} before them, so there is no change to report."
            )
        moved = [row for row in changes if row["delta"]]
        lead = ("; ".join(_change_sentence(row) for row in changes[:4])) + "."
        if not moved:
            return (
                f"Compared with the previous {days} days, nothing moved: {lead}"
            )
        return (
            f"Compared with the previous {days} days: {lead} "
            f"{len(moved)} of {len(changes)} tracked subject(s) moved."
        )
    # Also before the no-coverage guard. The verification desk is built
    # from story clusters and the source answer counts the watchlist's
    # own matches, so neither needs the lexical retriever to have found
    # anything -- and once the retriever stopped answering questions it
    # had no answer to, a reporter asking what needs independent
    # verification was told there was no stored coverage, beside a
    # panel listing three stories.
    if mode == "single_source":
        thin = [item for item in risk_items if item.get("source_count", 0) <= 1]
        if not risk_items:
            return (
                "Nothing on this watchlist has matched coverage in this window, "
                "so there is nothing whose spread can be checked."
            )
        if not thin:
            return (
                f"None of the {len(risk_items)} tracked subject(s) with coverage "
                "rests on a single outlet in this window. Spread is not the same "
                "as confirmation: outlets publishing within minutes of each other "
                "are usually carrying one report."
            )
        named = "; ".join(
            f"{item['label']} ({item['article_count']} item(s), one outlet)"
            for item in thin[:4]
        )
        return (
            f"{len(thin)} of {len(risk_items)} tracked subject(s) with coverage rest "
            f"on a single outlet: {named}. Attribute these rather than presenting "
            "them as established."
        )
    if mode == "verification":
        if verification:
            lines = [verification.get("headline") or ""]
            for story in (verification.get("stories") or [])[:3]:
                lines.append(
                    f"{story.get('title')}: {story.get('why')} {story.get('what_to_check')}"
                )
            return " ".join(line for line in lines if line).strip()
        return (
            "No story clusters matched this watchlist in the window, so there is "
            "nothing for the verification desk to rank. Independence is judged across "
            "a story's outlets, which needs the story to have been clustered first."
        )
    if mode == "sources":
        top_sources = ", ".join(f"{row['source_name']} ({row['article_count']})" for row in source_counts[:5])
        # Not "{client} is mentioned in": the account is a watchlist,
        # and for a newsroom desk or an agency it is the name of the
        # subscriber, which no article mentions at all.
        return (
            f"This watchlist matched {len(articles)} article(s) across "
            f"{len(source_counts)} source(s). "
            f"Top portals/sources in this answer: {top_sources or 'none'}."
        )
    if not articles:
        if legal_context:
            first_legal = legal_context[0]
            return (
                f"I found a stored legal research reference for this question [{first_legal.get('label', 'L1')}], "
                "but no matching news article in this client's permitted scope. "
                "Treat the legal item as a research lead unless it is marked lawyer verified."
            )
        return (
            f"I did not find stored coverage for {client_label} that matches this question in the permitted scope. "
            "Try a broader term, extend the date window, or add the missing person/topic to the watchlist."
        )
    latest = max(
        articles,
        key=lambda article: (
            article.published_at
            or article.fetched_at
            or article.ingested_at
            or datetime.datetime.min
        ),
    )
    latest_source = latest.source.name if latest.source else "Unknown"
    citation_by_article = {item.get("article_id"): item.get("label") for item in citations}
    latest_label = citation_by_article.get(latest.id, "S1")
    if mode == "attacks":
        if risk_items:
            top = risk_items[0]
            # "Who is criticizing me and why?" was answered with a
            # count of risk items and a count of articles -- both
            # already on the screen around the chat box, and neither
            # of them the question. The detections store who said it,
            # what they said, which outlet carried it and when, so the
            # answer is composed from those, the same way the brief
            # and the response pack are.
            situation = build_situation_summary(
                top.get("label") or client_label, top, days,
            )
            tail = (
                f" The most recent matched report is from {latest_source} [{latest_label}]."
            )
            if len(risk_items) > 1:
                others = ", ".join(
                    item.get("label", "?") for item in risk_items[1:4]
                )
                tail += f" Also flagged in this window: {others}."
            return situation["text"] + tail
        return (
            f"I found {len(articles)} recent mentions for {client_label}, but no strong attack-language risk item in this window. "
            f"The latest mention is a report from {latest_source}: {latest.title} [{latest_label}]."
        )
    if mode == "response_help":
        # The branch below used to sit outside this `if`, so `top` was
        # unbound whenever a client had coverage but no risk item, and
        # the no-risk answer underneath it was unreachable. "What can I
        # safely say in response?" is one of four buttons this
        # workspace offers, and for a quiet client it returned a 500.
        if risk_items:
            top = risk_items[0]
            return (
                f"For a response, start with the highest-risk item: {top['label']} ({top['severity']}). "
                f"Use the response pack for that item, cite [{latest_label}], and avoid claims not supported by the database. "
                + (
                    f"A legal research reference is available [{legal_context[0].get('label', 'L1')}], but it still requires the review status shown in the source trail."
                    if legal_context else
                    "No legal conclusion is included in this answer."
                )
            )
        return (
            f"I do not see an urgent response item for {client_label}. A short monitoring/holding line is safer than amplifying the story."
        )
    if mode == "latest":
        return (
            f"The latest stored mention I found is from {latest_source}: {latest.title}. "
            f"[{latest_label}] In total, this answer uses {len(articles)} matched article(s) across {len(source_counts)} source(s)."
        )
    entity_names = ", ".join(item["name"] for item in matched_entities[:5])
    # The substance first. Counting what was searched is not an answer
    # to "what is happening with me", and the headline is stored.
    return (
        f"The most recent matched report is {latest_source}: \"{latest.title}\" "
        f"[{latest_label}]. "
        f"It sits among {len(articles)} matched article(s) across "
        f"{len(source_counts)} source(s) in the permitted data for {client_label}. "
        f"Connected entities: {entity_names or 'none detected in the selected articles'}."
    )


def _client_chat_actions(
    mode: str,
    articles: list[Article],
    risk_items: list[dict],
    source_counts: list[dict],
) -> list[str]:
    actions = []
    if risk_items:
        actions.append("Open the top risk item response pack before making a public reply.")
        actions.append("Save the top risk item as a case if it needs follow-up.")
    if len(source_counts) <= 1 and articles:
        actions.append("Treat this as single-source until another source confirms or repeats it.")
    if mode == "response_help":
        actions.append("Use only cited facts in public copy; keep legal conclusions for lawyer review.")
    if articles:
        actions.append("Open original portal URLs before using any claim externally.")
    else:
        actions.append("Broaden the question or add a new watchlist item if this should be tracked.")
    return actions[:5]


def _client_brief_headline(
    client: Client,
    risk_items: list[dict],
    articles: list[Article],
) -> str:
    """The first line of the brief, and of the text copied out of it.

    The summary and the recommended actions below it already know who
    they are talking to. This line did not. It opened with the
    account's own name and graded the coverage as a "watchlist
    signal", so a newsroom read "Reporter Desk: Critical watchlist
    signal on Hristijan Mickoski" -- its own masthead standing where
    the subject of the story goes, in the vocabulary of someone who
    has been accused. A figure watching themselves got their name
    twice in the same sentence.
    """
    client_type = (
        client.client_type.value
        if hasattr(client.client_type, "value") else str(client.client_type)
    )
    language = getattr(client, "language", None)
    researching = client_type in RESEARCH_CLIENT_TYPES
    assessing = client_type in DUE_DILIGENCE_CLIENT_TYPES

    if risk_items:
        top = risk_items[0]
        severity = str(top["severity"])
        label = top["label"]
        if researching:
            return phrasebook.by_severity(
                "headline.research", severity, language, label=label,
            )
        if assessing:
            return phrasebook.by_severity(
                "headline.assessment", severity, language, label=label,
            )
        signal = phrasebook.by_severity(
            "headline.signal", severity, language, label=label,
        )
        # The subject is the account itself, so naming it twice says
        # nothing the second time.
        if label == client.name:
            return signal
        return phrasebook.phrase(
            "headline.for_client", language, client=client.name, line=signal,
        )

    if articles:
        count = len(articles)
        stem = "headline.matches.read" if researching else "headline.matches"
        line = phrasebook.counted(stem, count, language)
        if researching:
            return line
        return phrasebook.phrase(
            "headline.for_client", language, client=client.name, line=line,
        )

    quiet = phrasebook.phrase("headline.quiet", language)
    if researching:
        return quiet
    return phrasebook.phrase(
        "headline.for_client", language, client=client.name, line=quiet,
    )


def _client_brief_summary(
    client: Client,
    articles: list[Article],
    risk_items: list[dict],
    days: int = 1,
    watchlist_size: int | None = None,
) -> str:
    source_count = len({article.source_id for article in articles})
    language = getattr(client, "language", None)
    if not articles:
        # The window is named, not called "the selected window". An
        # account on its first day gets a fortnight (see
        # src.onboarding.first_brief), and "nothing in the selected
        # window" reads as "nothing today" -- a quiet morning and a
        # quiet fortnight are very different news about a politician,
        # and the sentence was telling the reader which one it was.
        #
        # The client type is no longer in it either. "No stored
        # articles matched this political_party watchlist" printed an
        # enum value at a reader, in English, inside a sentence about
        # their own account.
        span = (
            phrasebook.phrase("summary.window.day", language) if days <= 1
            else phrasebook.phrase("summary.window.days", language, days=days)
        )
        return phrasebook.phrase("summary.nothing_matched", language, span=span)
    # Composed from the detections rather than counted over them, the
    # same way the response pack's summary is.
    composed = build_brief_summary(
        # The real watchlist, not the risk items: those exclude
        # subjects with no signal, which are exactly the ones the
        # "had no coverage" line exists to report.
        watchlist_size=watchlist_size if watchlist_size is not None else len(risk_items),
        risk_items=risk_items,
        article_count=len(articles),
        source_count=source_count,
        days=days,
        language=language,
    )
    return composed["text"] + " " + phrasebook.phrase("summary.caveat", language)


#: The one next step that belongs to each kind of client, as a
#: phrasebook key. At module scope and not inside the function
#: because a test needs to see it: a journalist once fell through to
#: the generic advice when the dispatch named media_analyst and
#: forgot the role beside it, and the guard written for that read the
#: function's own source text with a regex, which broke the moment
#: the if/elif chain became this table. A table can be asserted
#: against directly.
BRIEF_NEXT_STEP = {
    ClientType.POLITICAL_PARTY: "brief.party",
    ClientType.POLITICAL_FIGURE: "brief.figure",
    ClientType.PR_AGENCY: "brief.agency",
    ClientType.JOURNALIST: "brief.journalist",
    ClientType.MEDIA_ANALYST: "brief.analyst",
    ClientType.BUSINESS_RISK: "brief.business",
    # Written for whoever compiles a digest, handed to the person
    # reading one.
    ClientType.DIASPORA: "brief.reader_skip",
}


def _client_brief_actions(
    client: Client,
    articles: list[Article],
    risk_items: list[dict],
) -> list[str]:
    actions = []
    client_type = (
        client.client_type.value
        if hasattr(client.client_type, "value") else str(client.client_type)
    )
    language = getattr(client, "language", None)
    # A reader is not going to publish a rebuttal, and telling them to
    # verify names and legal claims "before external use" describes a
    # job they do not have. Everything below the first line was written
    # for an operator and handed to everyone.
    reader = client_type in READER_CLIENT_TYPES
    # Who answers coverage on somebody's behalf. A newsroom, an
    # analyst and a due-diligence desk are all looking at a third
    # party, so none of them has a rebuttal to publish.
    defends_a_reputation = client_type in {
        ClientType.POLITICAL_FIGURE.value,
        ClientType.POLITICAL_PARTY.value,
        ClientType.PR_AGENCY.value,
    }
    if risk_items:
        top = risk_items[0]
        actions.append(phrasebook.phrase(
            "brief.start_with" if reader else "brief.review_first",
            language, label=top["label"], advice=top["recommended_action"],
        ))
    if defends_a_reputation and any(item.get("attack_count", 0) for item in risk_items):
        actions.append(phrasebook.phrase("brief.open_response_pack", language))
    if len({article.source_id for article in articles}) <= 1 and articles:
        actions.append(phrasebook.phrase(
            "brief.single_source.reader" if reader
            else "brief.single_source.operator",
            language,
        ))
    key = BRIEF_NEXT_STEP.get(client.client_type)
    if key:
        actions.append(phrasebook.phrase(key, language))
    if not actions:
        actions.append(phrasebook.phrase(
            "brief.nothing.reader" if reader else "brief.nothing.operator",
            language,
        ))
    actions.append(phrasebook.phrase(
        "brief.verify.reader" if reader else "brief.verify.operator", language,
    ))
    return actions[:6]


def _evidence_copy_lines(evidence_brief: list[dict], limit: int, empty: str) -> list[str]:
    """Evidence as it has to read once it leaves the product.

    Source name and date alone cannot be checked by whoever receives
    the paste, and the summary above now quotes an article, so without
    a label there is nothing tying the quote to the outlet that said
    it. The response pack's copy already carried both; these two did
    not, and they are the ones a client forwards to a comms team.
    """
    lines = []
    for index, item in enumerate(evidence_brief[:limit], start=1):
        url = item.get("url")
        tail = f" {url}" if url else " (no URL stored)"
        # The date only. This text is pasted into an email, and
        # "2026-10-29T15:07:05.275986" is noise there.
        published = str(item.get("published_at") or "")[:10] or "no date"
        lines.append(
            f"- [S{index}] {item.get('claim')} "
            f"({item.get('source_name')}, {published})"
            f"{tail}"
        )
    return lines or [empty]


def _client_brief_copy_text(
    headline: str,
    summary: str,
    evidence_brief: list[dict],
    recommended_actions: list[str],
) -> str:
    evidence_lines = _evidence_copy_lines(
        evidence_brief, 5, "- No matched source items in this period.",
    )
    action_lines = [f"- {action}" for action in recommended_actions]
    return "\n".join([
        headline,
        "",
        summary,
        "",
        "Evidence:",
        *evidence_lines,
        "",
        "Recommended actions:",
        *action_lines,
    ])


def _entity_brief_copy_text(
    entity_name: str,
    summary: str,
    evidence_brief: list[dict],
    related_entities: list[dict],
    recommended_actions: list[str],
) -> str:
    evidence_lines = _evidence_copy_lines(
        evidence_brief, 6, "- No recent source-backed evidence found.",
    )
    related_lines = [
        f"- {item.get('name')} ({item.get('shared_articles')} shared articles)"
        for item in related_entities[:6]
    ] or ["- No connected entities found."]
    action_lines = [f"- {action}" for action in recommended_actions]
    return "\n".join([
        f"Entity briefing: {entity_name}",
        "",
        summary,
        "",
        "Evidence:",
        *evidence_lines,
        "",
        "Connected entities:",
        *related_lines,
        "",
        "Verification notes:",
        *action_lines,
    ])


def _build_press_conference_outline(
    topic: str,
    objective: Optional[str],
    articles: list[Article],
) -> list[str]:
    evidence_line = (
        f"Evidence: cite {min(3, len(articles))} strongest sourced items with dates."
        if articles else
        "Evidence: say the party is still collecting verified material."
    )
    return [
        "Opening: one sentence that names the issue and the public interest.",
        f"Context: explain why {topic} matters now.",
        evidence_line,
        f"Position: {objective or 'state the party position and desired outcome.'}",
        "Accountability: name what institutions, officials, or opponents should answer.",
        "Legal caution: avoid accusing individuals of crimes unless backed by official proceedings.",
        "Close: repeat the requested action and invite questions.",
    ]


def _party_risk_warnings(articles: list[Article], attack_categories: dict) -> list[str]:
    warnings = [
        "Do not present allegations as proven facts unless supported by official documents or final decisions.",
        "Keep personal attacks separate from public-interest criticism.",
    ]
    if not articles:
        warnings.append("Coverage is thin for this query; mark claims as party position, not established fact.")
    if attack_categories:
        warnings.append(
            "Detected attack-language themes in the coverage; prepare sourced answers and avoid escalating tone."
        )
    if len({article.source_id for article in articles}) <= 1 and articles:
        warnings.append("Single-source coverage: verify independently before using it as a main argument.")
    return warnings


def _attack_detail_for_article(
    item: ClientWatchlistItem,
    article: Article,
) -> dict:
    """Extract a target-specific attack relation and preserve its source trail."""
    target_entity = item.entity
    # A value listing several names for the target gave the analyzer one
    # unusable alias -- the whole comma-separated string -- and so the
    # headline named the item by it too.
    names = watchlist_terms(item.label, item.value)
    target = target_entity.name if target_entity else (names[0] if names else "")
    aliases = list(names)
    if target_entity:
        aliases.extend((target_entity.metadata_json or {}).get("aliases", []) or [])
    #: every form that may appear in the text -> the name a client sees
    candidate_attackers: dict[str, str] = {}
    # Names that would have served as the attacker but have not been
    # approved for a client surface. Counted, never listed: the reason
    # they are excluded is that nobody has checked them, and the NER
    # model this product runs mislabels Macedonian people as places
    # often enough that an unchecked name is a real risk to publish.
    # The count is what tells an operator there is something in the
    # review queue standing between the client and an answer.
    names_awaiting_review = 0
    for mention in article.entity_mentions:
        entity = mention.entity
        if entity is None:
            continue
        entity_type = corrected_entity_type(entity.name, entity.entity_type.value)
        if entity_type not in (EntityType.PERSON.value, EntityType.ORGANIZATION.value):
            continue
        if not is_likely_entity_name(entity.name, entity_type):
            continue
        stripped_name = entity.name.strip()
        if not stripped_name[:1].isupper() and stripped_name.upper() != stripped_name:
            continue
        if entity_type == EntityType.PERSON.value:
            tokens = entity.name.split()
            if len(tokens) > 3 or not all(token[:1].isupper() for token in tokens):
                continue
        if not is_client_publishable_entity(entity):
            names_awaiting_review += 1
            continue
        # Under the names the article may actually spell them with, not
        # only the canonical one. Canonical names in this registry are
        # Cyrillic and an Albanian article writes "Filipçe", so a
        # canonical-only list can never attribute anything in the
        # Albanian press -- measured at nothing named in ten attacks,
        # `evals/attack_relations`. Capitalised forms only: "влада"
        # matches the Government too, and a common noun is not a name to
        # put on an accusation.
        for form in [entity.name, *((entity.metadata_json or {}).get("aliases") or [])]:
            form = str(form or "").strip()
            if form and (form[:1].isupper() or form.upper() == form):
                candidate_attackers[form] = entity.name
    detail = analyze_attack_text(
        title=article.title or "",
        content=article.content or "",
        target=target,
        target_aliases=aliases,
        candidate_attackers=sorted(candidate_attackers),
    )
    # A client is shown the entity's own name, never the inflected or
    # transliterated form that happened to be matched.
    if detail.get("attacker"):
        detail["attacker"] = candidate_attackers.get(detail["attacker"], detail["attacker"])
    article_date = article.published_at or article.fetched_at or article.ingested_at
    blocked_by = None
    if detail["unattributed_attack"]:
        blocked_by = "awaiting_review" if names_awaiting_review else "no_name_found"
    return {
        **detail,
        "attribution_blocked_by": blocked_by,
        "names_awaiting_review": names_awaiting_review,
        "article_id": article.id,
        "title": article.title,
        "url": article.url,
        "reported_by": article.source.name if article.source else "Unknown",
        "source_type": article.source.source_type if article.source else "unknown",
        "reliability_score": article.source.reliability_score if article.source else None,
        "published_at": article_date.isoformat() if article_date else None,
    }


def _attack_review_map(
    db: Session,
    watchlist_item_ids: list[int],
    article_ids: list[int],
) -> dict[tuple[int, int], AttackReview]:
    if not watchlist_item_ids or not article_ids:
        return {}
    reviews = db.query(AttackReview).filter(
        AttackReview.watchlist_item_id.in_(set(watchlist_item_ids)),
        AttackReview.article_id.in_(set(article_ids)),
    ).all()
    return {(review.watchlist_item_id, review.article_id): review for review in reviews}


# What the review queue can say about a row. The stored column's
# default is "pending", which is none of these, so a row in the
# schema's own default state was counted as nothing, sorted below
# the rejected ones, and unreachable through the "unreviewed"
# filter -- the queue reported "0 needs decision" above a list of
# rows waiting for exactly that.
REVIEW_STATUSES = {"unreviewed", "confirmed", "rejected", "corrected"}


def _review_status(stored: Optional[str]) -> str:
    """One vocabulary for the queue, whatever wrote the row."""
    return stored if stored in REVIEW_STATUSES else "unreviewed"


def _apply_attack_review(detail: dict, review: Optional[AttackReview]) -> dict:
    """Apply audited operator feedback before an attack reaches a client view."""
    if not review:
        return {**detail, "review_status": "unreviewed"}
    status = _review_status(review.status)
    reviewed = {
        **detail,
        "review_id": review.id,
        "review_status": status,
        "review_notes": review.notes,
    }
    if status == "rejected":
        return {
            **reviewed,
            "is_attack": False,
            # Rejected means rejected. Without this it would come back
            # through the unattributed door the next time the dashboard
            # was built, having lost only the name.
            "unattributed_attack": False,
            "attribution_blocked_by": None,
            "attacker": None,
            "allegation": None,
            "quote": None,
            "categories": [],
        }
    if status == "corrected":
        reviewed.update({
            "is_attack": True,
            "unattributed_attack": False,
            "attribution_blocked_by": None,
            "attacker": review.corrected_attacker or detail.get("attacker"),
            "target": review.corrected_target or detail.get("target"),
            "allegation": review.corrected_allegation or detail.get("allegation"),
            "categories": review.corrected_categories or detail.get("categories", []),
        })
    return reviewed


def _enrich_attack_spread(
    details: list[dict],
    article_count: int,
    source_count: int,
) -> list[dict]:
    if source_count >= 3:
        spread = "broad_spread"
    elif source_count == 2:
        spread = "multi_source"
    else:
        spread = "single_source"
    enriched = [
        {
            **detail,
            "spread": spread,
            "spread_article_count": article_count,
            "spread_source_count": source_count,
        }
        for detail in details
    ]
    return sorted(
        enriched,
        key=lambda detail: (
            detail.get("confidence") or 0,
            detail.get("published_at") or "",
        ),
        reverse=True,
    )


def _verification_desk_for(
    db: Session,
    client: Client,
    watchlist: list[ClientWatchlistItem],
    since: datetime.datetime,
    days: int,
) -> dict:
    """The verification desk for this client's matched story clusters.

    Lifted out of the endpoint so the chat can answer "what needs
    independent verification?" from the same computation the desk
    panel shows, rather than from a generic retrieval that had the
    answer on screen beside it and could not reach it.
    """
    articles = matching_watchlist_articles(db, client, watchlist, since, limit=120)
    cluster_ids = {
        link.cluster_id
        for link in db.query(StoryClusterArticle)
        .filter(StoryClusterArticle.article_id.in_([a.id for a in articles] or [-1]))
        .all()
    }
    clusters = (
        db.query(StoryCluster)
        .filter(StoryCluster.id.in_(cluster_ids or {-1}))
        .all()
    )
    return build_verification_desk(
        [_story_cluster_to_response(cluster) for cluster in clusters],
        days,
    )


def _build_watchlist_risk_items(
    db: Session,
    watchlist: list[ClientWatchlistItem],
    since: datetime.datetime,
    include_quiet: bool = False,
) -> list[dict]:
    """Build first-pass risk signals for tracked entities/keywords.

    ``include_quiet`` keeps items whose coverage carries no signal at
    all. The risk list drops them, correctly -- there is nothing to do
    about them. An agency desk is not a risk list: it answers "which
    of my accounts moved", and an account going quiet is movement.
    """
    risk_items: list[dict] = []
    # Every item on one watchlist belongs to one client, and what to
    # do about an item depends on what that client is.
    owner = watchlist[0].client if watchlist else None
    client_type = owner.client_type.value if owner else None
    # The row's advice is read on this client's own screen, so it is
    # written in the language they read it in.
    client_language = owner.language if owner else None
    article_rows_by_item = {
        item.id: articles_for_watchlist_item(db, item, since)
        for item in watchlist
    }
    review_map = _attack_review_map(
        db,
        [item.id for item in watchlist],
        [article.id for rows in article_rows_by_item.values() for article, _, _ in rows],
    )
    for item in watchlist:
        articles = article_rows_by_item[item.id]
        if not articles:
            continue

        negative_count = 0
        attack_count = 0
        attack_categories = {}
        total_mentions = 0
        sources = set()
        latest_at = None
        latest_article = None
        attack_details = []
        unattributed_attacks = []

        for article, sentiment, mention_count in articles:
            total_mentions += mention_count or 1
            sources.add(article.source.name if article.source else "Unknown")
            article_date = article.published_at or article.fetched_at or article.ingested_at
            if article_date and (latest_at is None or article_date > latest_at):
                latest_at = article_date
                latest_article = article
            if sentiment is not None and sentiment < -0.05:
                negative_count += 1
            detail = _apply_attack_review(
                _attack_detail_for_article(item, article),
                review_map.get((item.id, article.id)),
            )
            if detail["is_attack"]:
                attack_details.append(detail)
                attack_count += 1
                for category in detail["categories"]:
                    attack_categories[category] = attack_categories.get(category, 0) + 1
            elif detail["unattributed_attack"]:
                unattributed_attacks.append(detail)

        severity = _risk_severity(
            article_count=len(articles),
            source_count=len(sources),
            negative_count=negative_count,
            attack_count=attack_count,
            priority=item.priority,
            item_type=item.item_type.value,
            unattributed_attack_count=len(unattributed_attacks),
        )
        if severity == "none" and not include_quiet:
            continue
        score = _risk_score(
            article_count=len(articles),
            source_count=len(sources),
            negative_count=negative_count,
            attack_count=attack_count,
            priority=item.priority,
            monitoring=item.item_type.value in MONITORED_ITEM_TYPES,
        )

        attack_details = _enrich_attack_spread(
            attack_details,
            article_count=len(articles),
            source_count=len(sources),
        )

        risk_items.append({
            "watchlist_item_id": item.id,
            "label": item.label,
            "item_type": item.item_type.value,
            "severity": severity,
            # The number the bands were cut from. Two items can both
            # be "critical" and be nothing alike, and ordering by
            # volume inside the band put the loud one first.
            "risk_score": score,
            "article_count": len(articles),
            "source_count": len(sources),
            "negative_count": negative_count,
            "attack_count": attack_count,
            "attack_categories": attack_categories,
            # Attack language aimed at this item that the product will
            # not put a name to. Reported rather than dropped, because
            # an unanswerable question is not the same as no question.
            "unattributed_attack_count": len(unattributed_attacks),
            "unattributed_attacks": unattributed_attacks[:25],
            "names_awaiting_review": sum(
                detail["names_awaiting_review"] for detail in unattributed_attacks
            ),
            # Keep enough cited rows for attack-specific portal spread while
            # still bounding dashboard payload size.
            "attack_details": attack_details[:25],
            "mention_count": total_mentions,
            "latest_at": latest_at.isoformat() if latest_at else None,
            # The newest matched story, whether or not it was an
            # attack. The agency desk was reading its "most recent"
            # headline out of the attack list, so the accounts with
            # nothing hostile said about them -- most of them -- got
            # a client update with no story in it at all.
            "latest_title": latest_article.title if latest_article else None,
            "latest_source": (
                latest_article.source.name
                if latest_article is not None and latest_article.source
                else None
            ),
            "recommended_action": _recommended_action(
                severity, attack_count, item.item_type.value, client_type,
                language=client_language,
            ),
            "response_assist_enabled": item.response_assist_enabled,
        })

    severity_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3, "none": 4}
    return sorted(
        risk_items,
        key=lambda row: (
            severity_rank.get(row["severity"], 9),
            # Inside a band, the score decides. Volume used to, which
            # ranked a widely carried announcement above a corruption
            # accusation that both landed in "critical".
            -row["risk_score"],
            -row["article_count"],
        ),
    )


def _risk_item_from_article_rows(
    db: Session,
    item: ClientWatchlistItem,
    articles: list[tuple[Article, Optional[float], int]],
) -> dict:
    negative_count = 0
    attack_count = 0
    attack_categories = {}
    total_mentions = 0
    sources = set()
    latest_at = None
    attack_details = []
    unattributed_attacks = []
    review_map = _attack_review_map(
        db,
        [item.id],
        [article.id for article, _, _ in articles],
    )

    for article, sentiment, mention_count in articles:
        total_mentions += mention_count or 1
        sources.add(article.source.name if article.source else "Unknown")
        article_date = article.published_at or article.fetched_at or article.ingested_at
        if article_date and (latest_at is None or article_date > latest_at):
            latest_at = article_date
        if sentiment is not None and sentiment < -0.05:
            negative_count += 1
        detail = _apply_attack_review(
            _attack_detail_for_article(item, article),
            review_map.get((item.id, article.id)),
        )
        if detail["is_attack"]:
            attack_details.append(detail)
            attack_count += 1
            for category in detail["categories"]:
                attack_categories[category] = attack_categories.get(category, 0) + 1
        elif detail["unattributed_attack"]:
            unattributed_attacks.append(detail)

    severity = _risk_severity(
        article_count=len(articles),
        source_count=len(sources),
        negative_count=negative_count,
        attack_count=attack_count,
        priority=item.priority,
        item_type=item.item_type.value,
        unattributed_attack_count=len(unattributed_attacks),
    )
    attack_details = _enrich_attack_spread(
        attack_details,
        article_count=len(articles),
        source_count=len(sources),
    )
    return {
        "label": item.label,
        "item_type": item.item_type.value,
        "severity": severity,
        "article_count": len(articles),
        "source_count": len(sources),
        "negative_count": negative_count,
        "attack_count": attack_count,
        "attack_categories": attack_categories,
        "unattributed_attack_count": len(unattributed_attacks),
        "unattributed_attacks": unattributed_attacks[:25],
        "names_awaiting_review": sum(
            detail["names_awaiting_review"] for detail in unattributed_attacks
        ),
        "attack_details": attack_details[:25],
        "mention_count": total_mentions,
        "latest_at": latest_at.isoformat() if latest_at else None,
    }


def _contains_attack_language(text_value: str) -> bool:
    return bool(_attack_categories(text_value))


def _attack_categories(text_value: str) -> list[str]:
    return detect_attack_categories(text_value)


def _narrative_categories(text_value: str) -> list[str]:
    narrative_terms = {
        "corruption_and_tenders": [
            "corruption", "tender", "procurement", "bribe", "abuse of office",
            "корупција", "тендер", "набавка", "поткуп", "злоупотреба",
        ],
        "eu_integration": [
            "european union", "eu", "brussels", "screening", "accession",
            "еу", "европска унија", "брисел", "пристапување", "интеграција",
        ],
        "economy_prices": [
            "economy", "inflation", "prices", "budget", "wages", "investment",
            "економија", "инфлација", "цени", "буџет", "плати", "инвестиции",
        ],
        "judiciary_rule_of_law": [
            "court", "judge", "prosecutor", "rule of law", "justice",
            "суд", "судија", "обвинител", "правда", "владеење на правото",
        ],
        "elections_campaign": [
            "election", "campaign", "poll", "candidate", "coalition",
            "избори", "кампања", "анкета", "кандидат", "коалиција",
        ],
        "ethnic_relations": [
            "ethnic", "albanian", "macedonian", "minority", "language law",
            "етнич", "албан", "македон", "малцинство", "закон за јазици",
        ],
        "crime_security": [
            "crime", "police", "arrest", "security", "violence",
            "криминал", "полиција", "апсење", "безбедност", "насилство",
        ],
        "local_governance": [
            "municipality", "mayor", "council", "urban", "construction",
            "општина", "градоначалник", "совет", "урбан", "градба",
        ],
        "foreign_policy_region": [
            "bulgaria", "greece", "serbia", "kosovo", "nato", "region",
            "бугарија", "грција", "србија", "косово", "нато", "регион",
        ],
    }
    matches = []
    for narrative, terms in narrative_terms.items():
        if any(term in text_value for term in terms):
            matches.append(narrative)
    return matches


# A watchlist item the client tracks as an adversary. Coverage of
# them is intelligence about the other side, not an allegation
# against the client.
MONITORED_ITEM_TYPES = {WatchlistItemType.OPPONENT.value}

# How far the dashboard counts coverage before reporting a floor
# instead of a total. Far above a normal window, and bounded so one
# very loud client cannot make the query unbounded.
DASHBOARD_COVERAGE_CEILING = 500


# Past this many outlets, wider spread says nothing more about how
# much trouble an item is in. Uncapped, spread was the single largest
# term in the score.
SPREAD_SATURATION = 4

# What volume alone can reach. Severity is how much trouble the item
# is in, and trouble needs a sign of trouble: six outlets carrying a
# bank's branch-opening announcement was scored "critical" and put at
# the top of an agency's morning, above a corruption accusation
# against another of its accounts.
UNSIGNALLED_CEILING = "medium"

SEVERITY_ORDER = ["none", "low", "medium", "high", "critical"]


def _risk_score(
    article_count: int,
    source_count: int,
    negative_count: int,
    attack_count: int,
    priority: int,
    monitoring: bool,
) -> int:
    score = 0
    score += min(article_count, 8)
    score += min(source_count, SPREAD_SATURATION) * 2
    if not monitoring:
        score += negative_count * 2
        score += attack_count * 3
    score += max(0, 4 - priority)
    return score


def _risk_severity(
    article_count: int,
    source_count: int,
    negative_count: int,
    attack_count: int,
    priority: int,
    item_type: str | None = None,
    unattributed_attack_count: int = 0,
) -> str:
    """How much trouble this watchlist item is in, for the client.

    Opponents are scored on volume alone. Negative sentiment and
    attack language on an opponent item describe the opponent being
    criticised, which is not a risk to the client who is tracking
    them -- and scored as one it put a party's own opponent at the
    top of its war room as "critical: prepare response pack now,
    escalate for legal review", on five articles with zero attack
    signals. Anything the opponent said about the client is detected
    on the client's own items, where it belongs.
    """
    monitoring = item_type in MONITORED_ITEM_TYPES
    score = _risk_score(
        article_count, source_count, negative_count, attack_count,
        priority, monitoring,
    )

    if score >= 18:
        severity = "critical"
    elif score >= 12:
        severity = "high"
    elif score >= 7:
        severity = "medium"
    elif monitoring:
        severity = "low" if article_count else "none"
    elif attack_count or negative_count or unattributed_attack_count:
        severity = "low"
    else:
        severity = "none"

    # Loud is not the same as bad. With nothing negative detected,
    # all this item has is coverage, so it can be worth reading and
    # no more -- whatever the volume.
    if (
        not monitoring
        and not attack_count
        and not negative_count
        and not unattributed_attack_count
    ):
        if SEVERITY_ORDER.index(severity) > SEVERITY_ORDER.index(UNSIGNALLED_CEILING):
            return UNSIGNALLED_CEILING
    return severity


# Who the advice is written for. A defence client is deciding whether
# to answer something said about them; a newsroom is deciding whether
# a story stands up; a reader is deciding what to believe. They were
# all handed the same sentence.
RESEARCH_CLIENT_TYPES = {
    ClientType.JOURNALIST.value,
    ClientType.MEDIA_ANALYST.value,
}
READER_CLIENT_TYPES = {ClientType.DIASPORA.value}
# A desk screening a counterparty. The name on the watchlist is the
# company being assessed, not the subscriber, so "preserve evidence
# and escalate for legal review" was advice about somebody else's
# reputation -- next to this persona's own warning not to treat media
# allegations as proven.
DUE_DILIGENCE_CLIENT_TYPES = {ClientType.BUSINESS_RISK.value}

def by_phrase(stem: str, severity: str | None, language: str | None) -> str:
    """A severity-keyed sentence, falling back to the quiet one."""
    return phrasebook.by_severity(stem, severity, language)


def _recommended_action(
    severity: str,
    attack_count: int,
    item_type: str | None = None,
    client_type: str | None = None,
    language: str | None = None,
) -> str:
    """What this client should do about this item, in their language.

    A journalist researching a politician was told to "prepare a
    response pack now; preserve evidence and escalate for legal
    review" -- about their own subject, on coverage with zero attack
    signals. The sentence is written for someone defending a
    reputation, and it was the only sentence there was. Hence the four
    audiences below.

    The sentences used to live in three dicts here. They are in
    `src/phrasebook.py` now, with their Macedonian and Albanian beside
    them: this line is read on a client's own dashboard, and on 29
    November 2026 every one of them reached a Macedonian reader in
    English. `language` defaults to None, which is English, because
    the operator screens that call this have no client to ask.
    """
    if client_type in RESEARCH_CLIENT_TYPES:
        return by_phrase("action.research", severity, language)
    if client_type in READER_CLIENT_TYPES:
        return by_phrase("action.reader", severity, language)
    if client_type in DUE_DILIGENCE_CLIENT_TYPES:
        return by_phrase("action.assessment", severity, language)
    if item_type in MONITORED_ITEM_TYPES:
        # Never "escalate for legal review": there is nothing here to
        # answer. What the client needs is to know what was said.
        if severity in ("critical", "high"):
            return phrasebook.phrase("action.opponent.loud", language)
        if severity == "medium":
            return phrasebook.phrase("action.opponent.medium", language)
        return phrasebook.phrase("action.opponent.quiet", language)
    if severity in ("critical", "high", "medium"):
        return phrasebook.phrase(f"action.defence.{severity}", language)
    if attack_count:
        return phrasebook.phrase("action.defence.watch", language)
    return phrasebook.phrase("action.defence.none", language)


def _merge_facebook_monitors(
    country_config: dict,
    db: Session,
    country_code: str,
) -> dict:
    """Add active DB-managed Facebook pages to the country config."""
    pages = list(country_config.get("facebook_pages", []))
    monitors = (
        db.query(FacebookPageMonitor)
        .filter(
            FacebookPageMonitor.country_code == country_code,
            FacebookPageMonitor.is_active == True,
        )
        .all()
    )
    existing = {
        (page.get("url") or page.get("page_handle") or page.get("page_id"))
        for page in pages
    }
    for monitor in monitors:
        key = monitor.url or monitor.page_handle or monitor.page_id
        if key in existing:
            continue
        pages.append(_facebook_monitor_to_fetch_config(monitor))
    country_config["facebook_pages"] = pages
    return country_config


def _facebook_monitor_to_fetch_config(monitor: FacebookPageMonitor) -> dict:
    return {
        "name": monitor.name,
        "url": monitor.url,
        "page_handle": monitor.page_handle,
        "page_id": monitor.page_id,
        "enabled": monitor.is_active,
        "language": monitor.language,
        "source_type": monitor.source_type,
        "political_leaning": monitor.political_leaning,
        "ownership": monitor.ownership,
        "reliability_score": monitor.reliability_score,
        "monitor_type": monitor.monitor_type,
    }


def _mark_facebook_monitors_fetched(db: Session, country_code: str):
    now = utc_now()
    monitors = (
        db.query(FacebookPageMonitor)
        .filter(
            FacebookPageMonitor.country_code == country_code,
            FacebookPageMonitor.is_active == True,
        )
        .all()
    )
    for monitor in monitors:
        monitor.last_fetched_at = now
    db.commit()


def _add_ingestion_totals(total: dict, stats: dict):
    for key in ("total", "checked", "new", "duplicate", "duplicate_fuzzy", "error"):
        total[key] += stats.get(key, 0)
    if stats.get("stopped_early"):
        total["stopped_sources"] += 1


def _ingestion_source_status(
    discovered_urls: int,
    scraped_count: int,
    stats: dict,
    known_urls: int = 0,
) -> str:
    return classify_source_status(discovered_urls, scraped_count, stats, known_urls)


def _record_ingestion_source_stat(
    db: Session,
    run: IngestionRun,
    source: dict,
    discovered_urls: int,
    scraped_count: int,
    rss_count: int,
    stats: dict,
    status: str,
    raw_articles: list,
):
    word_counts = [
        len(article.content.split())
        for article in raw_articles
        if getattr(article, "content", None)
    ]
    average_word_count = round(sum(word_counts) / len(word_counts), 1) if word_counts else 0.0
    db.add(IngestionSourceStat(
        run_id=run.id,
        source_name=source.get("name", ""),
        source_url=source.get("url"),
        source_type=source.get("source_type", "news"),
        scraper_enabled=bool((source.get("scraper") or {}).get("enabled")),
        rss_enabled=bool(source.get("rss_feeds")),
        discovered_urls=discovered_urls,
        scraped_count=scraped_count,
        rss_count=rss_count,
        raw_count=stats.get("total", 0),
        checked_count=stats.get("checked", stats.get("total", 0)),
        new_count=stats.get("new", 0),
        duplicate_count=stats.get("duplicate", 0),
        duplicate_fuzzy_count=stats.get("duplicate_fuzzy", 0),
        duplicate_streak=stats.get("duplicate_streak", 0),
        stopped_early=bool(stats.get("stopped_early")),
        error_count=stats.get("error", 0),
        success_count=stats.get("new", 0) + stats.get("duplicate", 0) + stats.get("duplicate_fuzzy", 0),
        failed_count=stats.get("error", 0),
        average_word_count=average_word_count,
        status=status,
    ))
    db.commit()


def _upsert_facebook_source(db: Session, monitor: FacebookPageMonitor):
    """Mirror a Facebook monitor into sources for attribution and stats."""
    source = db.query(Source).filter(Source.url == monitor.url).first()
    if not source:
        source = Source(
            name=monitor.name,
            url=monitor.url,
            country_code=monitor.country_code,
            language=monitor.language,
            reliability_score=monitor.reliability_score,
            source_type=monitor.source_type,
            political_leaning=monitor.political_leaning,
            ownership=monitor.ownership,
            rss_feeds=[],
            is_active=monitor.is_active,
        )
        db.add(source)
        return

    source.name = monitor.name
    source.country_code = monitor.country_code
    source.language = monitor.language
    source.reliability_score = monitor.reliability_score
    source.source_type = monitor.source_type
    source.political_leaning = monitor.political_leaning
    source.ownership = monitor.ownership
    source.is_active = monitor.is_active


def _facebook_handle_from_url(url: str) -> Optional[str]:
    if "facebook.com/" not in url:
        return None
    tail = url.split("facebook.com/", 1)[1].strip("/")
    if not tail or tail.startswith("profile.php"):
        return None
    return tail.split("?")[0].split("/")[0]


def _code_to_filename(code: str) -> str:
    """Map country code to config filename."""
    mapping = {
        "mk": "north_macedonia",
        "rs": "serbia",
        "al": "albania",
        "bg": "bulgaria",
        "xk": "kosovo",
    }
    return mapping.get(code.lower(), code.lower())
