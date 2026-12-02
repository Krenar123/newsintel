export const API_BASE =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ?? "http://127.0.0.1:8000";

export type ArticleSummary = {
  text: string;
  summary_type: string;
  language: string;
};

export type ArticleCategory = {
  category: string;
  confidence: number;
  is_primary: boolean;
};

export type ArticleEntity = {
  entity_id: number;
  name: string;
  entity_type: string;
  mention_count: number;
  context?: string | null;
};

export type Article = {
  id: number;
  title: string;
  url: string;
  content?: string | null;
  source_name: string;
  author?: string | null;
  language: string;
  published_at?: string | null;
  fetched_at?: string | null;
  ingested_at?: string | null;
  ingestion_method: string;
  platform?: string | null;
  external_id?: string | null;
  platform_account_id?: string | null;
  platform_account_name?: string | null;
  word_count?: number | null;
  quality_status: string;
  quality_notes?: string | null;
  quality_reviewed_at?: string | null;
  image_url?: string | null;
  summaries: ArticleSummary[];
  categories: ArticleCategory[];
  entities: ArticleEntity[];
};

export type ArticleListResponse = {
  articles: Article[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
};

export type Entity = {
  id: number;
  name: string;
  canonical_name: string;
  entity_type: string;
  status: string;
  review_notes?: string | null;
  provenance?: string[];
  confidence?: number | null;
  publishable?: boolean;
  matched_aliases?: string[];
  decision_reasons?: string[];
  evidence_count?: number;
  trust_tier?: string;
  total_mentions: number;
  first_seen_at: string;
  last_seen_at: string;
};

/** A queued name, with what a reviewer needs to decide about it.
 *  The queue used to show a name and a mention count, which does not
 *  tell anybody whether it is a politician or a scraper artefact. */
export type ReviewCandidate = Entity & {
  article_count: number;
  source_count: number;
  outlets: string[];
  example?: string | null;
  evidence_tier: "corroborated" | "repeated" | "thin";
};

export type ReviewQueue = {
  candidates: ReviewCandidate[];
  total_queued: number;
  corroborated: number;
  repeated: number;
  thin: number;
  tier: string;
  note: string;
};

export type EntityReviewInput = {
  status?: string;
  entity_type?: string;
  name?: string;
  review_notes?: string;
};

export type EntityBulkHideResult = {
  checked: number;
  hidden: number;
  examples: Array<{
    id: number;
    name: string;
    entity_type: string;
    total_mentions: number;
    reasons?: string[];
  }>;
};

export type EntityQualityReport = {
  checked: number;
  suspicious_count: number;
  reason_counts: Record<string, number>;
  examples: Array<{
    id: number;
    name: string;
    entity_type: string;
    status: string;
    total_mentions: number;
    reasons: string[];
    candidate_score?: number | null;
    decision_reasons?: string[];
    evidence_count?: number;
    trust_tier?: string;
  }>;
};

export type SearchQuality = {
  country_code: string;
  status: string;
  article_count: number;
  entity_count: number;
  missing_article_search_text: number;
  missing_entity_search_text: number;
  /** Rows that look indexed but were written by an older normalizer, so
   *  they will not match searches that now work. Counted over a sample. */
  stale_article_search_text: number;
  stale_entity_search_text: number;
  sampled_articles: number;
  sampled_entities: number;
  stale_examples: string[];
  query_checks: Array<{
    label: string;
    query: string;
    variants: string[];
    article_total: number;
    entity_total: number;
    status: string;
  }>;
  recommendations: string[];
  backfill_command: string;
};

export type EntityLexiconCoverage = {
  country_code: string;
  lexicon_path: string;
  known_count: number;
  matched_count: number;
  missing_count: number;
  uncovered_count: number;
  matched_examples: Array<{
    lexicon_name: string;
    db_entity_id: number;
    db_name: string;
    entity_type: string;
    total_mentions: number;
    status: string;
  }>;
  missing_examples: Array<{
    name: string;
    entity_type: string;
    aliases: string[];
  }>;
  uncovered_entities: Array<{
    entity_id: number;
    name: string;
    entity_type: string;
    total_mentions: number;
    status: string;
    suggested_action: string;
  }>;
  recommendations: string[];
};

export type EntityLexiconAddResult = {
  status: string;
  path: string;
  backup?: string | null;
  entity_id: number;
  name: string;
  entity_type?: string;
  aliases?: string[];
  matched_lexicon_name?: string;
};

export type EntityArticle = {
  article_id: number;
  title: string;
  url: string;
  source_name: string;
  published_at?: string | null;
  mention_count: number;
  context?: string | null;
  sentiment?: number | null;
};

export type EntityDetail = {
  entity: Entity;
  articles: EntityArticle[];
  total: number;
  has_more: boolean;
};

export type EntitySentiment = {
  entity: { id: number; name: string; type: string };
  period_days: number;
  total_scored_mentions: number;
  overall_sentiment: number;
  sentiment_label: string;
  timeline: Array<{
    date: string;
    avg_sentiment: number;
    article_count: number;
    min_sentiment: number;
    max_sentiment: number;
  }>;
  recent_mentions: Array<{
    article_id: number;
    title: string;
    url: string;
    published_at?: string | null;
    sentiment_score: number;
    context?: string | null;
  }>;
};

export type Trend = {
  entity_id: number;
  name: string;
  entity_type: string;
  recent_mentions: number;
  recent_articles: number;
  previous_mentions: number;
  trend_score: number;
  trend_direction: string;
};

export type StoryCluster = {
  id: number;
  title: string;
  status: string;
  validation_explanation: string;
  country_code: string;
  article_count: number;
  source_count: number;
  original_source_count: number;
  aggregator_source_count: number;
  aggregator_sources: string[];
  high_reliability_source_count: number;
  average_reliability: number;
  spread_hours?: number | null;
  spread_score?: number;
  spread_velocity?: number;
  spread_label?: string;
  risk_flags: string[];
  first_published_at?: string | null;
  last_published_at?: string | null;
  summary?: string | null;
  sources: string[];
  source_breakdown: Array<{
    source_id: number;
    source_name: string;
    source_type: string;
    political_leaning: string;
    reliability_score: number;
    article_count: number;
    latest_published_at?: string | null;
  }>;
  articles: Array<{
    article_id: number;
    title: string;
    url: string;
    source_name: string;
    source_reliability?: number | null;
    published_at?: string | null;
    similarity_score: number;
  }>;
};

export type StorySpread = {
  country_code: string;
  period_days: number;
  generated_at: string;
  stories: StoryCluster[];
  summary: {
    validated: number;
    multi_source: number;
    aggregator_indexed: number;
    single_source: number;
  };
};

export type PoliticalRisk = {
  score: number;
  level: string;
  drivers: string[];
  breakdown: Record<string, number>;
  metrics: Record<string, unknown>;
  items: Array<{
    article_id: number;
    title: string;
    url: string;
    source_name: string;
    published_at?: string | null;
    attack_categories?: string[];
    narratives?: string[];
    political_context?: boolean;
    reliability?: number | null;
  }>;
  events: Array<{
    event_type: string;
    severity: string;
    title: string;
    why_it_matters?: string | null;
    source_count?: number;
    article_count?: number;
    recommended_action?: string;
  }>;
  alert_suggestions: Array<{
    type: string;
    label: string;
    criteria: Record<string, unknown>;
  }>;
};

export type DailyBrief = {
  country_code: string;
  generated_at: string;
  period_days: number;
  headline: string;
  risk: {
    score: number;
    level: string;
    drivers: string[];
    breakdown?: Record<string, number>;
    metrics: Record<string, unknown>;
    events?: PoliticalRisk["events"];
    alert_suggestions?: PoliticalRisk["alert_suggestions"];
  };
  validated_stories: StoryCluster[];
  trending_entities: Trend[];
  narratives: Narrative[];
  top_articles: Article[];
  recommended_actions: string[];
};

export type CategoryStat = {
  category: string;
  article_count: number;
};

export type Country = {
  name: string;
  code: string;
  languages: string[];
  source_count: number;
  feed_count: number;
};

export type Alert = {
  id: number;
  name: string;
  alert_type: string;
  channel: string;
  criteria: Record<string, unknown>;
  is_active: boolean;
  total_triggers?: number;
  last_triggered_at?: string | null;
};

export type AlertNotificationArticle = {
  id: number;
  title: string;
  url: string;
  source: string;
  reason?: string | null;
  sentiment?: number | null;
};

/** What one firing of an alert recorded.
 *
 *  `articles_matched` is how many articles matched. The payload's
 *  `articles` is a sample the engine kept, and `articles_shown` is its
 *  length -- the two are not the same number and a screen that prints
 *  the sample size as the finding is under-reporting the thing the
 *  client is paying to be told about.
 */
export type AlertNotification = {
  id: number;
  alert_id: number;
  articles_matched: number;
  sent_at: string;
  is_read?: boolean;
  delivered?: boolean;
  channel?: string;
  payload?: {
    message?: string;
    articles_shown?: number;
    articles?: AlertNotificationArticle[];
  } | null;
};

export type ClientAccessEntry = {
  at: string;
  actor_role: string;
  /** The person, not their address: a client is entitled to know who
   *  read their file and not to a staff directory. */
  actor_name?: string | null;
  route: string;
  method: string;
  status_code: number;
};

export type ClientAccessLog = {
  client_id: number;
  entries: ClientAccessEntry[];
  total: number;
  /** Split because one drowns the other: on the demo account all 676
   *  recorded reads were the client's own. */
  others_total: number;
  own_total: number;
  note?: string;
};

/** A conversation, as the list of past threads shows it. */
export type ClientChatConversation = {
  id: number;
  client_id: number;
  title: string;
  mode: string;
  message_count: number;
  created_at: string;
  updated_at: string;
  /** Only on the single-conversation fetch. The same turn type the
   *  answer's own `history` carries, so a restored thread renders
   *  through exactly the same path as a live one. */
  messages?: ClientChatTurn[];
};

export type WeeklyBriefSubscribers = {
  country_code: string;
  /** By status. Who is on the list is deliberately not served:
   *  "a route that exists is a route that leaks." */
  counts: Record<string, number>;
  email_enabled: boolean;
  sender_identity_set: boolean;
};

export type WeeklyBriefComposed = {
  id: number;
  title: string;
  stories: number;
  generation?: { mode?: string; model?: string | null };
  window?: { start?: string; end?: string };
};

/** What a send reports. A dry run composes every message in full --
 *  headers, per-recipient unsubscribe tokens, both bodies -- and
 *  sends none, so `would_send` is what would actually go out. */
export type WeeklyBriefSend = {
  dry_run: boolean;
  would_send?: number;
  sample_subject?: string | null;
  sent?: number;
  failed?: number;
  skipped?: number;
  /** Why nothing went out. The server has always reported this and
   *  the first version of the panel dropped it, so an operator with
   *  a confirmed subscriber on the list saw "0 would go out" and no
   *  reason -- the answer was in the response. */
  skipped_reason?: string | null;
};

/** Measured against the running API rather than guessed: the first
 *  draft of these types invented four fields that do not exist and
 *  missed six that do. */
export type RecanonicaliseReport = {
  dry_run: boolean;
  entities: number;
  /** Rows whose stored canonical name no longer matches what
   *  `canonicalize()` would produce. */
  stale: number;
  rewritten: number;
  /** Rows that would collide once rewritten, and so be merged away. */
  merges: number;
  sample?: unknown[];
  merge_sample?: unknown[];
};

export type WatchlistResolveReport = {
  country_code: string;
  applied: boolean;
  considered: number;
  resolved: unknown[];
  /** More than one registry entity matched, so nothing was attached. */
  ambiguous: unknown[];
  unresolved: unknown[];
};

export type DailyBriefSendReport = {
  country_code: string;
  considered: number;
  /** On a dry run this is what *would* have been sent; `would_send`
   *  carries the same number and is the one to read. */
  sent: number;
  failed: number;
  skipped_no_address: number;
  skipped_opted_out: number;
  errors: unknown[];
  dry_run: boolean;
  would_send?: number;
  subjects?: string[];
};

export type EntityReviewSummary = {
  total_queued: number;
  corroborated: number;
  repeated: number;
  thin: number;
  tier?: string;
  note?: string;
  candidates?: unknown[];
};

export type SavedSearch = {
  id: number;
  title: string;
  query?: string | null;
  filters: Record<string, string | number | boolean>;
  is_pinned: boolean;
  created_at: string;
  updated_at: string;
};

export type SavedSearchInput = {
  title: string;
  query?: string;
  filters: Record<string, string | number | boolean | undefined>;
  is_pinned?: boolean;
};

export type RiskAlertSuggestionInput = {
  suggestion_type: string;
  label: string;
  criteria: Record<string, unknown>;
  user_email: string;
  country_code: string;
  channel: string;
  cooldown_minutes: number;
};

export type AlertInput = {
  name: string;
  user_email: string;
  alert_type: string;
  channel: string;
  criteria: Record<string, unknown>;
  channel_config?: Record<string, unknown>;
  country_code?: string;
  cooldown_minutes: number;
};

export type IngestResult = {
  total: number;
  new: number;
  duplicate: number;
  error: number;
};

export type RelatedEntity = {
  entity_id: number;
  name: string;
  entity_type: string;
  shared_articles: number;
  mention_count: number;
};

export type EntityBriefing = {
  entity: Entity;
  generated_at: string;
  period_days: number;
  headline: string;
  summary: string;
  sentiment: {
    score: number;
    label: string;
    scored_mentions: number;
  };
  /** The shape of what the archive holds about this name, as opposed to
   *  the requested window. A thin answer here is the correct answer. */
  history: {
    mentions_held: number;
    first_seen?: string | null;
    last_seen?: string | null;
    months_held: number;
    depth: "none" | "shallow" | "partial" | "deep";
    by_year: Array<{ year: number; mentions: number }>;
    sparse_years: number[];
    can_support_first_time_claim: boolean;
    first_time_reason: string;
    headline: string;
    note: string;
  };
  mention_timeline: Array<{
    date: string;
    mentions: number;
    article_count: number;
  }>;
  source_coverage: Array<{
    source_name: string;
    source_type: string;
    reliability_score?: number | null;
    article_count: number;
    mention_count: number;
  }>;
  connected_entities: RelatedEntity[];
  story_clusters: StoryCluster[];
  evidence_brief: EvidenceBriefItem[];
  source_articles: Article[];
  recommended_actions: string[];
  copy_text: string;
};

export type SourceStat = {
  source_id: number;
  name: string;
  url: string;
  country_code: string;
  language: string;
  reliability_score: number;
  source_type: string;
  political_leaning: string;
  ownership?: string | null;
  is_active: boolean;
  article_count: number;
  processed_count: number;
  latest_article_at?: string | null;
  yaml_configured?: boolean;
  scraper_enabled?: boolean;
  rss_enabled?: boolean;
  yaml_note?: string | null;
  min_word_count?: number | null;
  listing_urls?: string[];
};

export type SourceUpdateInput = {
  is_active?: boolean;
  reliability_score?: number;
  source_type?: string;
  political_leaning?: string;
  ownership?: string;
  language?: string;
  scraper_enabled?: boolean;
  rss_enabled?: boolean;
  min_word_count?: number;
  note?: string;
  persist_to_yaml?: boolean;
};

export type ScraperPreflight = {
  source_name: string;
  source_url?: string | null;
  scraper_enabled: boolean;
  rss_enabled: boolean;
  discovered_urls: number;
  success_count: number;
  failed_count: number;
  average_word_count: number;
  min_word_count?: number;
  max_word_count?: number;
  status: string;
  error_sample?: string | null;
  sample_urls: string[];
  failed_urls?: string[];
  failure_details?: Array<{
    url: string;
    error?: string | null;
    title?: string | null;
    word_count?: number;
  }>;
  suggested_fix: string;
};

export type SourceDrilldown = {
  source?: (SourceStat & { rss_feeds?: string[]; last_fetched_at?: string | null }) | null;
  suggested_fix: string;
  latest_error?: string | null;
  recent_runs: Array<{
    id: number;
    run_id: number;
    status: string;
    checked_at: string;
    discovered_urls: number;
    scraped_count: number;
    rss_count: number;
    raw_count: number;
    new_count: number;
    duplicate_count: number;
    duplicate_fuzzy_count: number;
    duplicate_streak: number;
    stopped_early: boolean;
    error_count: number;
    failed_count: number;
    average_word_count: number;
    error_sample?: string | null;
  }>;
};

export type BackupStatus = {
  database_url: string;
  backup_dir: string;
  latest?: BackupItem | null;
  /** The newest backup that would actually restore, which after a
   *  corrupt one is not the same as the newest backup. */
  latest_restorable?: BackupItem | null;
  backups: BackupItem[];
  restore_note: string;
};

export type BackupItem = {
  filename: string;
  path: string;
  size_bytes: number;
  created_at: string;
  /** From opening the file, not from its size: a truncated backup has a
   *  perfectly respectable size and timestamp. */
  verified_status?: "ok" | "empty" | "corrupt" | "wrong_schema" | "unreadable";
  restorable?: string;
  counts?: Record<string, number | null>;
};

export type BackupVerification = {
  filename: string;
  verified_status: string;
  restorable: string;
  note: string;
};

export type LaunchChecklist = {
  country_code: string;
  overall: string;
  checks: Array<{ key: string; label: string; status: string; detail: string }>;
};

export type TimelinePoint = {
  date: string;
  article_count: number;
  source_count: number;
  date_basis: string;
};

export type Narrative = {
  narrative: string;
  article_count: number;
  source_count: number;
  latest_at?: string | null;
  examples: Array<{
    article_id: number;
    title: string;
    url: string;
    source_name: string;
    published_at?: string | null;
  }>;
};

export type Client = {
  id: number;
  name: string;
  email?: string | null;
  client_type: string;
  plan: string;
  country_code: string;
  language: string;
  risk_tolerance: string;
  is_active: boolean;
  settings: Record<string, unknown>;
  /** Whether this account may generate a response draft or press brief
   *  in its own name. Watching is unaffected either way. */
  identity_verified: boolean;
  identity_verified_at?: string | null;
  created_at: string;
};

/** The staff view of the same thing: who recorded it and on what basis.
 *  Never sent to the client -- the note names third parties. */
export type IdentityVerification = {
  client_id: number;
  client_name: string;
  identity_verified: boolean;
  identity_verified_at?: string | null;
  verified_by?: string | null;
  verification_note?: string | null;
};

export type User = {
  id: number;
  email: string;
  name: string;
  role: string;
  client_id?: number | null;
  is_active: boolean;
  created_at: string;
  last_login_at?: string | null;
};

export type UserInput = {
  email: string;
  name: string;
  password: string;
  role: string;
  client_id?: number | null;
  is_active: boolean;
};

export type LoginResponse = {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: User;
  /** True when this account must carry a second factor and has not
   *  enrolled one. The session can reach the enrolment routes and
   *  nothing else until it does. The server has always sent this; the
   *  type did not declare it, so no screen could act on it and the
   *  account simply met 403 on every page. */
  second_factor_setup_required: boolean;
};

/** Returned once, at enrolment, and never again. */
export type TotpSetup = {
  secret: string;
  provisioning_uri: string;
  /** The URI as a square, rendered by the server so the app needs no
   *  QR library. */
  qr_svg: string;
  note: string;
};

export type WatchlistItem = {
  id: number;
  client_id: number;
  item_type: string;
  label: string;
  value: string;
  entity_id?: number | null;
  source_id?: number | null;
  facebook_page_url?: string | null;
  priority: number;
  alert_enabled: boolean;
  response_assist_enabled: boolean;
  notes?: string | null;
  created_at: string;
};

export type ClientInput = {
  name: string;
  email?: string;
  client_type: string;
  plan: string;
  country_code: string;
  language: string;
  risk_tolerance: string;
  settings: Record<string, unknown>;
};

export type WatchlistItemInput = {
  item_type: string;
  label: string;
  value: string;
  entity_id?: number | null;
  source_id?: number | null;
  facebook_page_url?: string;
  priority: number;
  alert_enabled: boolean;
  response_assist_enabled: boolean;
  notes?: string;
};

export type AttackDetail = {
  is_attack: boolean;
  /** Target and an explicit attack verb in one sentence, with nobody we
      may name as the speaker. Never true at the same time as is_attack. */
  unattributed_attack?: boolean;
  /** Why no name: "awaiting_review" when a candidate is in the review
      queue, "no_name_found" when the model found nobody. */
  attribution_blocked_by?: "awaiting_review" | "no_name_found" | null;
  names_awaiting_review?: number;
  target?: string | null;
  attacker?: string | null;
  allegation?: string | null;
  quote?: string | null;
  categories: string[];
  confidence: number;
  confidence_label: string;
  extraction_basis: string[];
  article_id: number;
  title: string;
  url: string;
  reported_by: string;
  source_type: string;
  reliability_score?: number | null;
  published_at?: string | null;
  spread?: string;
  spread_article_count?: number;
  spread_source_count?: number;
  review_id?: number | null;
  review_status?: "unreviewed" | "confirmed" | "rejected" | "corrected" | string;
  review_notes?: string | null;
};

export type AttackReviewQueue = {
  country_code: string;
  period_days: number;
  summary: {
    total: number;
    unreviewed: number;
    confirmed: number;
    rejected: number;
    corrected: number;
  };
  candidates: Array<{
    review_id?: number | null;
    review_status: string;
    review_notes?: string | null;
    client_id: number;
    client_name: string;
    watchlist_item_id: number;
    watchlist_label: string;
    article_id: number;
    title: string;
    url: string;
    source_name: string;
    published_at?: string | null;
    attacker?: string | null;
    target?: string | null;
    allegation?: string | null;
    quote?: string | null;
    categories: string[];
    confidence: number;
    confidence_label: string;
    extraction_basis: string[];
  }>;
};

export type RiskItem = {
  watchlist_item_id: number;
  label: string;
  item_type: string;
  severity: string;
  /** The number the severity band was cut from, so two items in the
      same band can still be ordered against each other. */
  risk_score?: number;
  article_count: number;
  source_count: number;
  negative_count: number;
  attack_count: number;
  attack_categories?: Record<string, number>;
  attack_details?: AttackDetail[];
  /** Attack language aimed at this item that we will not put a name to.
      Counted separately from attack_count, which requires an attacker:
      zero attributed attacks beside a non-zero count here means the
      finding is real and the speaker is not established. */
  unattributed_attack_count?: number;
  unattributed_attacks?: AttackDetail[];
  /** How many candidate attacker names are sitting in the review queue
      behind those findings. Never the names themselves. */
  names_awaiting_review?: number;
  mention_count: number;
  latest_at?: string | null;
  latest_title?: string | null;
  latest_source?: string | null;
  recommended_action: string;
  response_assist_enabled: boolean;
};

export type AttackTimeline = {
  watchlist_item: WatchlistItem;
  period_days: number;
  event_count: number;
  source_count?: number;
  attack_event_count?: number;
  negative_event_count?: number;
  spread_label?: string;
  timeline_summary?: string;
  recommended_urgency?: string;
  first_seen_at?: string | null;
  last_seen_at?: string | null;
  first_seen?: {
    article_id: number;
    title: string;
    url: string;
    source_name: string;
    event_at?: string | null;
  } | null;
  amplifiers: Array<{ source_name: string; count: number }>;
  attack_categories: Record<string, number>;
  events: Array<{
    article_id: number;
    title: string;
    url: string;
    source_name: string;
    source_type: string;
    reliability_score?: number | null;
    published_at?: string | null;
    fetched_at?: string | null;
    event_at?: string | null;
    sentiment?: number | null;
    mention_count: number;
    attack_language: boolean;
    /** Attack language aimed at the tracked item with no speaker we may
        name. Not attack_language, and not a plain mention either. */
    unattributed_attack?: boolean;
    attack_categories: string[];
    attacker?: string | null;
    target?: string | null;
    allegation?: string | null;
    quote?: string | null;
    attack_confidence?: number | null;
    attack_confidence_label?: string | null;
    extraction_basis?: string[];
    ingestion_method: string;
    platform?: string | null;
  }>;
};

export type ClientDashboard = {
  client: Client;
  watchlist: WatchlistItem[];
  metrics: Record<string, number | string>;
  risk_items: RiskItem[];
  recent_articles: Article[];
};

export type SavedTopicWatch = {
  watchlist_item: WatchlistItem;
  period_days: number;
  article_count: number;
  source_count: number;
  validation_status: string;
  latest_at?: string | null;
  sources: string[];
  sample_articles: Article[];
  recommended_action: string;
};

export type ClientDailyBrief = {
  client: Client;
  generated_at: string;
  period_days: number;
  headline: string;
  summary: string;
  risk_items: RiskItem[];
  evidence_brief: EvidenceBriefItem[];
  recommended_actions: string[];
  matched_articles: Article[];
  copy_text: string;
  /** Plain-language version, present only for general-reader tiers. */
  digest?: ReaderDigest | null;
};

export type ReaderDigest = {
  headline: string;
  summary: string;
  note: string;
  stories: {
    article_id: number;
    what_happened: string;
    who_is_involved: string[];
    why_you_see_this: string;
    how_widely_reported: string;
    confidence: "widely_reported" | "reported_twice" | "reported_once" | "unknown";
    source_name: string;
    /** Other outlets among this reader's own matches that carried the
        same story, so one story reads as one entry. */
    also_reported_by?: string[];
    url: string;
    published_at?: string | null;
  }[];
};

export type AgencyTriageDesk = {
  watchlist_item_id: number;
  label: string;
  status: "needs_attention" | "monitor" | "quiet";
  movement: "new" | "rising" | "steady" | "fading";
  movement_note: string;
  severity: string;
  article_count: number;
  previous_article_count: number;
  source_count: number;
  attack_count: number;
  latest_headline?: string | null;
  latest_source?: string | null;
  what_to_send: string;
};

export type AgencyTriage = {
  client: Client;
  generated_at: string;
  window_days: number;
  accounts_tracked: number;
  accounts_with_coverage: number;
  needs_attention: number;
  headline: string;
  desks: AgencyTriageDesk[];
  note: string;
};

/** A question this briefing's own gaps invite, with the weakness it came
 *  from. Ordered hardest first. */
export type PressQuestion = {
  question: string;
  why_they_will_ask: string;
  how_to_answer: string;
  risk: "high" | "medium" | "low";
  evidence: Array<{ source_name?: string | null; claim?: string | null; url?: string | null }>;
};

export type PressQuestionSet = {
  topic: string;
  questions_prepared: number;
  high_risk: number;
  headline: string;
  questions: PressQuestion[];
  note: string;
};

export type AttackLine = {
  theme: string;
  /** Whether this accusation is new, getting louder, the same as before,
   *  or gone. It decides whether there is an earlier statement to stay
   *  consistent with. */
  state: "new" | "escalating" | "recurring" | "quiet";
  article_count: number;
  previous_article_count: number;
  outlets: string[];
  new_outlets: string[];
  attackers: string[];
  new_attackers: string[];
  latest_headline?: string | null;
  latest_url?: string | null;
  latest_source?: string | null;
  latest_published_at?: string | null;
  what_it_means: string;
};

export type AttackChangeReport = {
  client: Client;
  generated_at: string;
  window_days: number;
  lines_tracked: number;
  new_lines: number;
  escalating_lines: number;
  recurring_lines: number;
  quiet_lines: number;
  headline: string;
  lines: AttackLine[];
  note: string;
};

export type VerificationStory = {
  cluster_id: number;
  title: string;
  summary?: string | null;
  /** What the journalist may do with this story right now. */
  verdict: "confirm_first" | "check_attribution" | "safe_to_cite";
  why: string;
  what_to_check: string;
  original_source_count: number;
  /** Outlets that published alongside the first report: what syndication
   *  looks like, rather than confirmation. */
  same_moment_sources: string[];
  /** Outlets that published late enough to have checked for themselves. */
  independent_sources: string[];
  aggregator_source_count: number;
  average_reliability: number;
  article_count: number;
  spread_hours?: number | null;
  first_published_at?: string | null;
  last_published_at?: string | null;
};

export type VerificationDesk = {
  client: Client;
  generated_at: string;
  window_days: number;
  stories_checked: number;
  needs_confirmation: number;
  needs_attribution_check: number;
  safe_to_cite: number;
  headline: string;
  stories: VerificationStory[];
  note: string;
};

/** The free public weekly brief. No client, no watchlist, and the only
 *  endpoint in this file that needs no token. */
export type WeeklyBriefStory = {
  cluster_id: number;
  title: string;
  source_count: number;
  article_count: number;
  status: string;
  outlets: string[];
  spread: string;
  lead_url?: string | null;
  lead_source?: string | null;
  published_at?: string | null;
  article_ids: number[];
};

export type WeeklyBrief = {
  id: number;
  title: string;
  country_code: string;
  published_at: string;
  headline: string;
  opening: string;
  window_label: string;
  stories: WeeklyBriefStory[];
  names: Array<{ name: string; entity_type: string; story_count: number }>;
  citations: Array<{
    label: string;
    title: string;
    source_name?: string | null;
    url?: string | null;
    spread: string;
  }>;
  body: string[];
  generation: { mode?: string; model?: string | null; grounding_validated?: boolean };
  article_count: number;
  disclaimer: string;
};

export type ClientChatInput = {
  question: string;
  days?: number;
  mode?: string;
  include_wider_context?: boolean;
  conversation_id?: number;
};

export type ClientChatTurn = {
  id: number;
  role: "user" | "assistant" | string;
  content: string;
  citations: CitationItem[];
  metadata: Record<string, unknown>;
  created_at: string;
};

export type ClientChatResponse = {
  client: Client;
  question: string;
  mode: string;
  conversation_id: number;
  turn_number: number;
  answer: string;
  summary: string;
  restrictions: string[];
  suggested_actions: string[];
  citations: CitationItem[];
  claims: Array<{
    text: string;
    citation_labels: string[];
    status: string;
    confidence?: number | null;
    requires_lawyer_review?: boolean;
  }>;
  legal_context: Array<Record<string, unknown>>;
  source_articles: Article[];
  matched_entities: Array<{
    entity_id: number;
    name: string;
    entity_type: string;
    mention_count: number;
    article_count: number;
  }>;
  confidence: BriefingConfidence;
  generation: {
    mode?: "ai" | "local" | string;
    provider?: string;
    model?: string | null;
    grounding_validated?: boolean;
    reason?: string;
  };
  retrieval: {
    engine?: string;
    query_terms?: string[];
    considered_count?: number;
    eligible_count?: number;
    returned_count?: number;
    source_count?: number;
    abstained?: boolean;
    abstention_reason?: string;
    top_results?: Array<Record<string, unknown>>;
  };
  history: ClientChatTurn[];
  saved_briefing_id?: number | null;
  disclaimer: string;
};

export type ClientUsage = {
  client: Client;
  plan: string;
  limits: Record<string, number>;
  usage: Record<string, number>;
  features: Record<string, boolean>;
};

export type PartyBriefingInput = {
  topic: string;
  objective?: string;
  requirements?: string;
  audience?: string;
  tone?: string;
  include_entities: string[];
  include_opponents: string[];
  include_legal_context: boolean;
  date_from?: string;
  date_to?: string;
  include_watchlist: boolean;
  max_articles: number;
};

export type GuidanceStrategy = {
  public_posture?: string;
  decision?: string;
  severity?: string;
  primary_line?: string;
  safe_opening?: string;
  opening_frame?: string;
  response_angle?: string;
  message_angle?: string;
  publication_gate?: string;
  tone_guidance?: string;
  evidence_to_use?: Array<{
    label?: string;
    source_name?: string;
    claim?: string;
    url?: string;
    safe_use?: string;
  }>;
  supported_claims?: string[];
  claims_to_avoid?: string[];
  questions_to_answer_before_publish?: string[];
  operator_notes?: string[];
  /** Only present once a grounded AI provider is configured. */
  ai_recommended_actions?: string[];
};

export type PartyBriefing = {
  client: Client;
  topic: string;
  objective?: string | null;
  audience?: string | null;
  tone?: string | null;
  date_range: string;
  coverage_summary: string;
  verified_facts: EvidenceBriefItem[];
  /** Several outlets carrying one story within the independence gap. */
  one_story_claims?: EvidenceBriefItem[];
  single_source_claims: EvidenceBriefItem[];
  evidence_brief: EvidenceBriefItem[];
  citation_pack: CitationItem[];
  claim_support_matrix: ClaimSupportItem[];
  claims_to_verify: string[];
  confidence: BriefingConfidence;
  grounding_contract: GroundingContract;
  briefing_strategy: GuidanceStrategy;
  suggested_talking_points: string[];
  press_conference_outline: string[];
  press_questions?: PressQuestionSet;
  draft_outputs: {
    press_statement?: string;
    short_social_response?: string;
    /** Guidance for the spokesperson, not text to publish. */
    attack_rebuttal?: string;
    qa_prep?: Array<{ question: string; answer: string }>;
    /** Per-language versions of the two publishable drafts. */
    translations?: Record<string, { press_statement?: string; short_social_response?: string }>;
    /** Only present once a grounded AI provider is configured. */
    ai_evidence_bound_opening?: {
      text: string;
      status?: string;
      grounding_validated?: boolean;
      language?: string;
    };
  };
  do_not_say_unless_verified: string[];
  risk_warnings: string[];
  legal_context: LegalContextItem[];
  source_articles: Article[];
  disclaimer: string;
};

export type ClaimSupportItem = {
  claim: string;
  status: string;
  supporting_article_count: number;
  supporting_source_count: number;
  supporting_article_ids: number[];
  legal_review_required: boolean;
  safe_use: string;
  evidence: EvidenceBriefItem[];
};

export type EvidenceBriefItem = {
  article_id: number;
  claim: string;
  source_name: string;
  source_type: string;
  reliability_score?: number | null;
  published_at?: string | null;
  url: string;
  use_in_briefing: string;
};

export type CitationItem = {
  label: string;
  inline: string;
  article_id?: number | null;
  claim?: string | null;
  source_name?: string | null;
  source_type?: string | null;
  reliability_score?: number | null;
  published_at?: string | null;
  url?: string | null;
  /** Whether these citations may be one story rather than several.
   *  "later_coverage" is deliberately not a claim of corroboration:
   *  timing cannot tell a second check from a separate development. */
  corroboration?: "first_report" | "same_moment" | "standalone" | "unknown";
  safe_use: string;
};

export type TopicBriefing = {
  query: string;
  generated_at: string;
  period_days: number;
  country_code: string;
  headline: string;
  summary: string;
  validation_status: string;
  article_count: number;
  source_count: number;
  timeline: Array<{ date: string; article_count: number; source_count: number }>;
  source_coverage: Array<{
    source_name: string;
    source_type: string;
    reliability_score?: number | null;
    article_count: number;
    latest_at?: string | null;
  }>;
  top_entities: Array<{
    entity_id: number;
    name: string;
    entity_type: string;
    mention_count: number;
    article_count: number;
  }>;
  evidence_brief: EvidenceBriefItem[];
  recent_articles: Article[];
  recommended_actions: string[];
};

export type BriefingConfidence = {
  level?: string;
  score?: number;
  /** How many articles matched. */
  article_count?: number;
  /** How many of them the evidence list below holds. */
  evidence_shown?: number;
  source_count?: number;
  official_legal_refs?: number;
  reason?: string;
};

export type GroundingContract = {
  decision?: string;
  public_use?: string;
  evidence_ready?: boolean;
  citation_ready?: boolean;
  legal_review_required?: boolean;
  article_count?: number;
  source_count?: number;
  citation_count?: number;
  unsupported_claim_count?: number;
  single_source_claim_count?: number;
  legal_review_count?: number;
  blocked_public_claims?: string[];
  caution_claims?: string[];
  rules?: string[];
};

export type LegalContextItem = {
  area: string;
  use_for: string;
  guidance: string;
  status: string;
  source_url?: string | null;
  article_refs?: string | null;
  confidence_score?: number;
  legal_basis_status?: string;
  requires_lawyer_review?: boolean;
  safe_use?: string;
  warning?: string;
};

export type ResponseDraft = {
  version_id?: string;
  tone: string;
  text: string;
  mk_text?: string;
  sq_text?: string;
  language?: string;
  use_case?: string;
  status?: string;
  public_readiness?: string;
  risk_level?: string;
};

export type PrecedentEpisode = {
  category: string;
  label: string;
  article_count: number;
  source_count: number;
  first_seen?: string | null;
  last_seen?: string | null;
  days_since?: number | null;
  examples: {
    article_id: number;
    title: string;
    url: string;
    source_name: string;
    published_at?: string | null;
  }[];
};

export type Precedent = {
  status: "repeat" | "first_occurrence" | "not_enough_history" | "no_allegation";
  headline: string;
  guidance: string;
  basis: string;
  signal: string;
  lookback_days: number;
  window_start: string;
  archive_starts?: string | null;
  episodes: PrecedentEpisode[];
};

export type ResponsePack = {
  client: Client;
  watchlist_item: WatchlistItem;
  severity: string;
  situation_summary: string;
  evidence_brief: EvidenceBriefItem[];
  citation_pack: CitationItem[];
  claim_support_matrix: ClaimSupportItem[];
  claims_to_verify: string[];
  confidence: BriefingConfidence;
  grounding_contract: GroundingContract;
  attack_analysis: {
    what_is_the_attack?: string;
    why_it_matters?: string;
    where_it_spread?: string;
    source_depth?: string;
    safest_response_angle?: string;
    historical_context_note?: string;
    top_sources?: string[];
    attack_categories?: Record<string, number>;
    /** Only present once a grounded AI provider is configured. */
    ai_explanation?: string;
  };
  precedent: Precedent;
  response_strategy: GuidanceStrategy;
  recommended_posture: string;
  legal_review_flags: string[];
  legal_context: LegalContextItem[];
  evidence_steps: string[];
  draft_responses: ResponseDraft[];
  source_articles: Article[];
  disclaimer: string;
};

export type Incident = {
  id: number;
  client_id: number;
  watchlist_item_id?: number | null;
  title: string;
  severity: string;
  status: string;
  summary?: string | null;
  recommended_posture?: string | null;
  legal_review_flags: string[];
  evidence_steps: string[];
  draft_responses: ResponseDraft[];
  source_article_ids: number[];
  first_seen_at: string;
  last_seen_at: string;
  created_at: string;
};

export type IncidentInput = {
  watchlist_item_id?: number | null;
  title: string;
  severity: string;
  status: string;
  summary?: string;
  recommended_posture?: string;
  legal_review_flags: string[];
  evidence_steps: string[];
  draft_responses: ResponseDraft[];
  source_article_ids: number[];
};

export type Evidence = {
  id: number;
  incident_id: number;
  article_id?: number | null;
  url: string;
  title?: string | null;
  source_name?: string | null;
  evidence_type: string;
  captured_at: string;
  published_at?: string | null;
  content_hash?: string | null;
  screenshot_path?: string | null;
  notes?: string | null;
};

export type EvidenceInput = {
  article_id?: number | null;
  url: string;
  title?: string;
  source_name?: string;
  evidence_type: string;
  published_at?: string;
  content_hash?: string;
  screenshot_path?: string;
  notes?: string;
};

export type FacebookPageMonitor = {
  id: number;
  name: string;
  url: string;
  page_handle?: string | null;
  page_id?: string | null;
  country_code: string;
  language: string;
  monitor_type: string;
  source_type: string;
  political_leaning: string;
  ownership?: string | null;
  reliability_score: number;
  is_active: boolean;
  last_fetched_at?: string | null;
  notes?: string | null;
  created_at: string;
};

export type FacebookPageMonitorInput = {
  name: string;
  url: string;
  page_handle?: string;
  page_id?: string;
  country_code: string;
  language: string;
  monitor_type: string;
  source_type: string;
  political_leaning: string;
  ownership?: string;
  reliability_score: number;
  is_active: boolean;
  notes?: string;
};

export type FacebookStatus = {
  country_code: string;
  token_configured: boolean;
  api_version: string;
  configured_pages: number;
  active_pages: number;
  never_fetched_pages: number;
  recent_facebook_posts_7d: number;
  latest_post?: Article | null;
};

export type FacebookFetchResult = {
  country_code: string;
  token_configured: boolean;
  raw_posts: number;
  ingestion: {
    total: number;
    new: number;
    duplicate: number;
    duplicate_fuzzy?: number;
    error: number;
  };
  processing: {
    processed: number;
    errors: number;
  };
};

export type ReportResponse = {
  report_id: number;
  file_path: string;
  article_count: number;
  categories: string[];
  date_range: string;
};

export type ReportItem = {
  id: number;
  title: string;
  country_code: string;
  format: string;
  categories_filter?: Record<string, unknown> | null;
  date_from: string;
  date_to: string;
  file_path?: string | null;
  article_count: number;
  created_at: string;
  download_url: string;
};

export type SubscriptionInput = {
  email: string;
  name?: string;
  country_code: string;
  categories?: string[] | null;
  frequency: string;
  format: string;
};

export type Subscription = SubscriptionInput & {
  id: number;
  is_active: boolean;
  last_sent_at?: string | null;
};

export type SavedBriefingInput = {
  briefing_type: string;
  title: string;
  country_code: string;
  topic?: string | null;
  entity_id?: number | null;
  watchlist_item_id?: number | null;
  report_id?: number | null;
  status?: string;
  folder?: string | null;
  tags?: string[];
  notes?: string | null;
  payload: Record<string, unknown>;
  source_article_ids: number[];
  confidence: Record<string, unknown>;
};

export type SavedBriefing = SavedBriefingInput & {
  id: number;
  client_id?: number | null;
  created_at: string;
  updated_at: string;
};

export type LegalDocument = {
  id: number;
  title: string;
  country_code: string;
  legal_area: string;
  source_url?: string | null;
  source_name?: string | null;
  source_status: string;
  language: string;
  tags: string[];
  summary?: string | null;
  reference_text?: string | null;
  content_hash?: string | null;
  local_path?: string | null;
  downloaded_at?: string | null;
  text_length: number;
  article_refs?: string | null;
  confidence_score: number;
  date_accessed: string;
  verified_at?: string | null;
  notes?: string | null;
  created_at: string;
};

export type LegalDocumentInput = {
  title: string;
  country_code: string;
  legal_area: string;
  source_url?: string;
  source_name?: string;
  source_status: string;
  language: string;
  tags: string[];
  summary?: string;
  reference_text?: string;
  article_refs?: string;
  confidence_score: number;
  notes?: string;
};

export type LegalReviewInput = {
  decision: string;
  reviewer_name: string;
  reviewer_organization?: string;
  notes: string;
};

export type LegalReview = LegalReviewInput & {
  id: number;
  legal_document_id: number;
  reviewer_user_id?: number | null;
  status_before: string;
  status_after: string;
  reviewed_at: string;
  created_at: string;
};

export type LegalReviewAssignmentInput = {
  reviewer_name: string;
  reviewer_email?: string;
  reviewer_organization?: string;
  reviewer_jurisdiction?: string;
  qualification_reference?: string;
  scope: string;
  due_at?: string;
  notes?: string;
};

export type LegalReviewAssignment = LegalReviewAssignmentInput & {
  id: number;
  legal_document_id: number;
  assigned_by_user_id?: number | null;
  status: string;
  completed_at?: string | null;
  qualification_verified_at?: string | null;
  created_at: string;
  updated_at: string;
};

export type LegalQuality = {
  country_code: string;
  status: string;
  total: number;
  status_counts: Record<string, number>;
  official_or_verified: number;
  lawyer_verified_count: number;
  needs_review_count: number;
  outdated_count: number;
  areas: Array<{ area: string; count: number }>;
  required_coverage: Array<{
    key: string;
    label: string;
    status: string;
    total_references: number;
    official_or_verified: number;
    needs_review: number;
    top_references: Array<{
      id: number;
      title: string;
      source_status: string;
      confidence_score: number;
    }>;
  }>;
  /** Where counsel time would help most: the library's own gaps ranked
   *  by how often the product actually needs each area. */
  counsel_priorities: {
    window_days: number;
    areas_tracked: number;
    unbacked_in_use: number;
    headline: string;
    areas: Array<{
      key: string;
      label: string;
      demand: number;
      state: "unbacked" | "unverified" | "assigned" | "covered";
      priority: number;
      reference_count: number;
      signed_off_count: number;
      what_to_ask_counsel: string;
    }>;
    note: string;
  };
  coverage_summary: {
    covered: number;
    research_lead: number;
    missing: number;
  };
  recommendations: string[];
};

export type IngestionRun = {
  id: number;
  country_code: string;
  run_type: string;
  status: string;
  started_at: string;
  finished_at?: string | null;
  total_sources: number;
  total_raw: number;
  total_new: number;
  total_duplicate: number;
  total_duplicate_fuzzy: number;
  total_error: number;
  notes?: string | null;
};

export type SchedulerStatus = {
  country_code: string;
  status: string;
  inferred_running: boolean;
  process?: {
    pid?: number | null;
    running: boolean;
    pid_file: string;
  };
  heartbeat?: {
    exists: boolean;
    path: string;
    age_minutes?: number | null;
    healthy: boolean;
    payload?: Record<string, unknown> | null;
    error?: string;
  };
  interval_minutes: number;
  last_run_at?: string | null;
  last_run_status?: string | null;
  last_run_id?: number | null;
  next_expected_run_at?: string | null;
  stale_minutes?: number | null;
  stale_warning: boolean;
  start_command: string;
  stop_hint: string;
  logs: {
    stdout: string;
    stderr: string;
  };
};

export type LiveOpsStatus = {
  country_code: string;
  overall: string;
  generated_at: string;
  target_interval_minutes: number;
  duplicate_stop_threshold: number;
  scheduler: {
    status?: string | null;
    process_running?: boolean;
    heartbeat_healthy?: boolean;
    heartbeat_age_minutes?: number | null;
    stale_minutes?: number | null;
    stale_warning?: boolean;
    next_expected_run_at?: string | null;
  };
  last_run?: IngestionSourceHealth["run"] | null;
  ingestion: {
    raw_total: number;
    new_total: number;
    duplicate_total: number;
    duplicate_rate: number;
    caught_up_sources: number;
    attention_sources: number;
    healthy_sources: number;
    rss_only_sources: number;
  };
  attention_sources: IngestionSourceHealth["sources"];
  caught_up_sources: IngestionSourceHealth["sources"];
  recommendations: string[];
};

export type ClientBriefReadiness = {
  client_id: number;
  client_name: string;
  client_type: string;
  plan: string;
  watchlist_items: number;
  matched_articles: number;
  source_count: number;
  risk_items: number;
  high_risk_items: number;
  ready: boolean;
  status: string;
  recommendation: string;
};

export type IngestionSourceHealth = {
  run?: {
    id: number;
    status: string;
    started_at: string;
    finished_at?: string | null;
    total_sources: number;
    total_raw: number;
    total_new: number;
    total_duplicate: number;
    total_duplicate_fuzzy: number;
    total_error: number;
  } | null;
  summary?: {
    latest_run_age_minutes?: number | null;
    healthy_count: number;
    caught_up_count: number;
    rss_only_count: number;
    attention_count: number;
    recommendations: string[];
  };
  sources: Array<{
    id: number;
    source_name: string;
    source_url?: string | null;
    source_type: string;
    scraper_enabled: boolean;
    rss_enabled: boolean;
    discovered_urls: number;
    scraped_count: number;
    rss_count: number;
    raw_count: number;
    checked_count: number;
    new_count: number;
    duplicate_count: number;
    duplicate_fuzzy_count: number;
    duplicate_streak: number;
    stopped_early: boolean;
    error_count: number;
    success_count: number;
    failed_count: number;
    average_word_count: number;
    status: string;
    error_sample?: string | null;
    checked_at: string;
  }>;
};

export type SourceReliability = {
  country_code: string;
  run_count: number;
  summary: {
    average_score: number;
    excellent_count: number;
    stable_count: number;
    watch_count: number;
    broken_count: number;
    recommendations: string[];
  };
  sources: Array<{
    source_name: string;
    source_url?: string | null;
    source_type: string;
    configured_reliability?: number | null;
    political_leaning: string;
    ownership?: string | null;
    score: number;
    status: string;
    attempts: number;
    healthy_runs: number;
    attention_runs: number;
    raw_total: number;
    new_total: number;
    duplicate_total: number;
    duplicate_rate: number;
    error_total: number;
    error_rate: number;
    stopped_early_runs: number;
    latest_status: string;
    latest_checked_at?: string | null;
    latest_error_sample?: string | null;
    recommendations: string[];
  }>;
};

export type SourceConfigValidation = {
  country_code: string;
  config_path: string;
  summary: {
    total_sources: number;
    healthy_count: number;
    warning_count: number;
    critical_count: number;
    disabled_count: number;
    db_only_count: number;
    issue_count: number;
  };
  recommendations: string[];
  sources: Array<{
    source_name: string;
    source_url?: string | null;
    db_source_id?: number | null;
    active: boolean;
    rss_enabled: boolean;
    rss_feed_count: number;
    scraper_enabled: boolean;
    listing_url_count: number;
    selector_count: number;
    critical_count: number;
    warning_count: number;
    status: string;
    issues: Array<{
      severity: string;
      field: string;
      message: string;
      suggested_fix: string;
    }>;
  }>;
  db_only_sources: string[];
};

export type SourceSyncResult = {
  country_code: string;
  created_count: number;
  updated_count: number;
  unchanged_count: number;
  created: Array<{ status: string; source_id?: number | null; name: string; url: string; changes: string[] }>;
  updated: Array<{ status: string; source_id?: number | null; name: string; url: string; changes: string[] }>;
  unchanged: Array<{ status: string; source_id?: number | null; name: string; url: string; changes: string[] }>;
  db_only_sources: string[];
  validation_summary: SourceConfigValidation["summary"];
};

export type OpsFixQueue = {
  country_code: string;
  generated_at: string;
  summary: {
    total: number;
    p0: number;
    p1: number;
    p2: number;
    /** How many rows this response carried, as opposed to how much
     *  work is waiting. */
    shown: number;
    /** The backlog ran past the ceiling, so `total` is a floor. The
     *  server has sent this since the queue was written; nothing read
     *  it, so the badge said "500" when it meant "500 or more". */
    total_capped: boolean;
    by_area: Record<string, number>;
  };
  items: Array<{
    priority: string;
    area: string;
    title: string;
    detail: string;
    suggested_action: string;
    source_name?: string | null;
    source_url?: string | null;
    source_id?: number | null;
    source_stat_id?: number | null;
    article_id?: number | null;
    entity_id?: number | null;
    entity_type?: string | null;
    url?: string | null;
  }>;
};

export type ArticleQualityAudit = {
  country_code: string;
  method: string;
  issue_count: number;
  /** The scan stopped at its ceiling rather than at the end of the
   *  corpus, so `issue_count` is a floor. */
  issue_count_capped: boolean;
  reason_counts: Record<string, number>;
  cleanup_command: string;
  issues: Array<{
    article_id: number;
    source_name: string;
    title: string;
    url: string;
    published_at?: string | null;
    ingested_at?: string | null;
    ingestion_method: string;
    word_count?: number | null;
    quality_status: string;
    quality_notes?: string | null;
    quality_reviewed_at?: string | null;
    reasons: string[];
  }>;
};

export type ArticleQualityReviewInput = {
  quality_status: "active" | "approved" | "needs_review" | "excluded";
  quality_notes?: string;
};

export type ArticleBulkExcludeResult = {
  checked: number;
  excluded: number;
  article_ids: number[];
};

export type IntelligenceQA = {
  country_code: string;
  generated_at: string;
  score: number;
  status: string;
  checks: Array<{
    key: string;
    label: string;
    status: string;
    detail: string;
    recommendation: string;
  }>;
  recommendations: string[];
  signals: {
    scheduler: Record<string, unknown>;
    sources: Record<string, unknown>;
    story_spread: Record<string, number>;
    article_quality: {
      issue_count: number;
      reason_counts: Record<string, number>;
    };
    entity_quality: {
      checked: number;
      suspicious_count: number;
      reason_counts: Record<string, number>;
    };
  };
};

/** Fired when the stored session is rejected, so the app can re-prompt for login. */
export const SESSION_EXPIRED_EVENT = "newsintel:session-expired";

/** A session that is valid but owes a second factor. Distinct from an
 *  expired one: signing out would be wrong, because the account is
 *  one code away from working. Raised from `request` so a reload
 *  half-way through enrolment lands back on the enrolment screen
 *  rather than inside a product that 403s every page. */
export const SECOND_FACTOR_REQUIRED_EVENT = "newsintel:second-factor-required";

/** A response the server refused, carrying the status so callers can tell
 *  "try again" apart from "this will never work". */
export class ApiError extends Error {
  readonly status: number;
  /** What the server said, when it said anything beyond the code.
   *
   *  The server explains its refusals -- why a draft is closed, which
   *  allowance ran out, what the operator must do -- and this class used
   *  to throw all of that away and keep "403 Forbidden". The screen then
   *  had nothing to show but the status line, which is the shape of
   *  defect this codebase keeps finding: the product knows and the
   *  screen does not say. */
  readonly detail?: string;
  /** The machine-readable half, where there is one, so a screen can
   *  branch on the reason rather than on the wording. */
  readonly reason?: string;
  /** What an allowance refusal (402) carries besides its sentence.
   *
   *  `entitlements.check` sends `used`, `limit`, `remaining` and
   *  `resets_at` as a dict precisely so a screen can say "two of your
   *  three are left, and they come back on the 28th" without parsing
   *  prose (docs/PRODUCT_DIRECTION.md section 2). This class kept the
   *  message and dropped the numbers, so the promise could not be
   *  kept. */
  readonly allowance?: {
    feature?: string;
    kind?: string;
    used?: number | null;
    limit?: number | null;
    remaining?: number | null;
    resets_at?: string | null;
  };

  constructor(
    status: number,
    statusText: string,
    path: string,
    body?: { detail?: unknown },
  ) {
    const raw = body?.detail;
    const detail =
      typeof raw === "string"
        ? raw
        : raw && typeof raw === "object" && typeof (raw as { message?: unknown }).message === "string"
          ? ((raw as { message: string }).message)
          : undefined;
    super(detail ?? `${status} ${statusText}: ${path}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.reason =
      raw && typeof raw === "object" && typeof (raw as { reason?: unknown }).reason === "string"
        ? ((raw as { reason: string }).reason)
        : undefined;
    this.allowance =
      status === 402 && raw && typeof raw === "object"
        ? (raw as ApiError["allowance"])
        : undefined;
  }
}

/** A refusal, with the numbers the server sent, as one sentence.
 *
 *  The server's own message says what ran out. This adds when it
 *  comes back, which is the half a client actually acts on: "used all
 *  3 of your response drafts" is a dead end, and "they come back on
 *  28 December" is a plan for the morning. */
export function allowanceRefusal(error: unknown): string | undefined {
  if (!(error instanceof ApiError) || error.status !== 402) return undefined;
  const sentence = error.detail ?? "That is not included in your plan.";
  const resets = error.allowance?.resets_at;
  if (!resets) return sentence;
  const when = new Date(resets);
  if (Number.isNaN(when.getTime())) return sentence;
  return `${sentence} They come back on ${when.toLocaleDateString(undefined, {
    day: "numeric", month: "long",
  })}.`;
}

export class UnauthorizedError extends ApiError {
  constructor(path: string) {
    super(401, "Unauthorized", path);
    this.name = "UnauthorizedError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = localStorage.getItem("newsintel_token");
  const headers = new Headers(init?.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (response.status === 401 && token) {
    localStorage.removeItem("newsintel_token");
    localStorage.removeItem("newsintel_user");
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    throw new UnauthorizedError(path);
  }
  if (!response.ok) {
    // A refusal body is small and the server always sends JSON; a
    // malformed one must not turn a 403 into a parse error.
    let body: { detail?: unknown } | undefined;
    try {
      body = await response.json();
    } catch {
      body = undefined;
    }
    if (
      response.status === 403
      && String(body?.detail ?? "").includes("needs a second factor")
    ) {
      window.dispatchEvent(new Event(SECOND_FACTOR_REQUIRED_EVENT));
    }
    throw new ApiError(response.status, response.statusText, path, body);
  }
  return response.json() as Promise<T>;
}

async function post<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

async function patch<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

async function put<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export type SchedulerRunStarted = {
  status: string;
  pid?: number;
  /** The server's clock, not the browser's: the two are not the same one. */
  requested_at?: string;
};

/** What became of a run the dashboard started. "pending" means the
 *  spawned process has not written its first row yet. */
export type IngestionRunProgress = {
  state: "pending" | "running" | "finished";
  since: string;
  run: {
    id: number;
    run_type: string;
    status: string;
    started_at: string;
    finished_at?: string | null;
    elapsed_seconds: number;
    total_sources: number;
    total_raw: number;
    total_new: number;
    total_duplicate: number;
    total_error: number;
    notes?: string | null;
  } | null;
};

/** What the stored-article audit looks at. Shared so the panel and the
 *  bulk action it sits next to cannot drift apart again. */
const ARTICLE_AUDIT_SCOPE = "method=scrape&limit=12";

/** Onboarding -- docs/PRODUCT_DIRECTION.md section E. The invitation is
 *  issued by an operator; everything after the link is the client's own. */
export type ClientTypeChoice = {
  value: string;
  blurb: string;
  /** Features this answer turns off whatever the plan includes. */
  withholds: string[];
};

export type InvitationPreview = {
  email: string;
  organisation_name?: string | null;
  country_code: string;
  language: string;
  expires_at: string;
  choices: ClientTypeChoice[];
};

export type Invitation = {
  id: number;
  email: string;
  organisation_name?: string | null;
  plan?: string | null;
  country_code: string;
  language: string;
  status: string;
  invited_by?: string | null;
  note?: string | null;
  created_at: string;
  expires_at: string;
  accepted_at?: string | null;
  client_id?: number | null;
};

/** The only response that carries the token. Shown once; the server
 *  keeps a hash, so a lost link is re-issued and never looked up. */
export type IssuedInvitation = Invitation & { accept_path: string };

export type OnboardingResult = {
  client: Client;
  access_token: string;
  token_type: string;
  expires_at: string;
  user: User;
  applied_defaults: string[];
  identity_verification_needed: boolean;
  second_factor_setup_required: boolean;
};

export type EntityRequest = {
  id: number;
  client_id: number;
  client_name?: string | null;
  name: string;
  entity_type: string;
  note?: string | null;
  status: string;
  watchlist_item_id?: number | null;
  entity_id?: number | null;
  entity_name?: string | null;
  decided_by?: string | null;
  decision_note?: string | null;
  decided_at?: string | null;
  created_at: string;
};

export type WatchlistInput = {
  item_type: string;
  label: string;
  value: string;
  entity_id?: number | null;
  priority?: number;
};

/** Billing, as section 2 settled it: an operator records what a bank
 *  transfer bought, and rows are additive so the history stays
 *  readable. */
export type SellableFeature = {
  name: string;
  kind: "stock" | "flow" | "ceiling" | "switch";
  label: string;
  meaning: string;
};

export type FeatureAllowance = {
  kind: string;
  label: string;
  source: "plan" | "grant";
  unlimited: boolean;
  limit: number | null;
  used: number | null;
  remaining: number | null;
  period?: string;
  period_start?: string;
  resets_at?: string | null;
  enabled?: boolean;
};

export type EntitlementGrant = {
  id: number;
  client_id: number;
  feature: string;
  quantity: number;
  period: string;
  starts_at: string;
  ends_at?: string | null;
  granted_by?: string | null;
  note?: string | null;
  created_at: string;
};

export type ClientEntitlements = {
  client: Client;
  plan: string;
  features: Record<string, FeatureAllowance>;
  grants: EntitlementGrant[];
};

export const api = {
  login: (email: string, password: string, totpCode?: string) =>
    post<LoginResponse>("/api/v1/auth/login", {
      email, password,
      ...(totpCode ? { totp_code: totpCode } : {}),
    }),
  startSecondFactor: () => post<TotpSetup>("/api/v1/auth/2fa/setup", {}),
  sellableFeatures: () =>
    request<{ features: SellableFeature[] }>("/api/v1/admin/features"),
  clientEntitlements: (clientId: number) =>
    request<ClientEntitlements>(`/api/v1/clients/${clientId}/entitlements`),
  grantEntitlement: (
    clientId: number,
    input: {
      feature: string;
      quantity: number;
      period: string;
      ends_at?: string | null;
      note?: string;
    },
  ) => post<EntitlementGrant>(
    `/api/v1/admin/clients/${clientId}/entitlements`, input,
  ),
  confirmSecondFactor: (code: string) =>
    post<User>("/api/v1/auth/2fa/confirm", { code }),
  disableSecondFactor: (code: string) =>
    post<User>("/api/v1/auth/2fa/disable", { code }),
  // Onboarding. The two public ones are deliberately called without a
  // token: the person walking through has no account yet, which is
  // the thing they are here to get.
  invitationPreview: (token: string) =>
    request<InvitationPreview>(`/api/v1/onboarding/${encodeURIComponent(token)}`),
  acceptInvitation: (
    token: string,
    input: {
      name: string;
      contact_name?: string;
      client_type: string;
      password: string;
      language?: string;
    },
  ) => post<OnboardingResult>(`/api/v1/onboarding/${encodeURIComponent(token)}`, input),
  invitations: () =>
    request<Invitation[]>("/api/v1/admin/onboarding/invitations"),
  createInvitation: (input: {
    email: string;
    organisation_name?: string;
    plan?: string | null;
    country_code?: string;
    language?: string;
    note?: string;
    expires_in_days?: number;
  }) => post<IssuedInvitation>("/api/v1/admin/onboarding/invitations", input),
  revokeInvitation: (invitationId: number) =>
    post<Invitation>(
      `/api/v1/admin/onboarding/invitations/${invitationId}/revoke`, {},
    ),
  createWatchlistItem: (clientId: number, input: WatchlistInput) =>
    post<WatchlistItem>(`/api/v1/clients/${clientId}/watchlist`, input),
  deleteWatchlistItem: (clientId: number, itemId: number) =>
    request<{ status: string }>(
      `/api/v1/clients/${clientId}/watchlist/${itemId}`, { method: "DELETE" },
    ),
  requestEntity: (
    clientId: number,
    input: { name: string; entity_type?: string; note?: string; watch_now?: boolean },
  ) => post<EntityRequest>(`/api/v1/clients/${clientId}/entity-requests`, input),
  entityRequests: (status = "pending") =>
    request<EntityRequest[]>(
      `/api/v1/admin/entity-requests?status=${encodeURIComponent(status)}`,
    ),
  decideEntityRequest: (
    requestId: number,
    input: { decision: "approved" | "declined"; entity_id?: number; note?: string },
  ) => post<EntityRequest>(
    `/api/v1/admin/entity-requests/${requestId}/decision`, input,
  ),
  me: () => request<User>("/api/v1/auth/me"),
  logout: () => post<{ status: string }>("/api/v1/auth/logout", {}),
  users: () => request<User[]>("/api/v1/users"),
  createUser: (input: UserInput) => post<User>("/api/v1/users", input),
  health: () => request<{ status: string; timestamp: string }>("/health"),
  countries: () => request<Country[]>("/api/v1/countries"),
  articles: (params: URLSearchParams) =>
    request<ArticleListResponse>(`/api/v1/articles?${params.toString()}`),
  savedSearches: () => request<SavedSearch[]>("/api/v1/saved-searches"),
  createSavedSearch: (input: SavedSearchInput) =>
    post<SavedSearch>("/api/v1/saved-searches", input),
  updateSavedSearch: (searchId: number, input: Partial<SavedSearchInput>) =>
    patch<SavedSearch>(`/api/v1/saved-searches/${searchId}`, input),
  deleteSavedSearch: (searchId: number) =>
    request<{ status: string; id: number }>(`/api/v1/saved-searches/${searchId}`, { method: "DELETE" }),
  /** The watchlist on its own, so editing it does not have to pull
   *  the whole dashboard back. The route existed and nothing called
   *  it: the client's copy arrived inside the dashboard payload. */
  clientWatchlist: (clientId: number) =>
    request<WatchlistItem[]>(`/api/v1/clients/${clientId}/watchlist`),
  entities: (params: URLSearchParams) =>
    request<Entity[]>(`/api/v1/entities?${params.toString()}`),
  entityReviewQueue: (tier = "corroborated", status = "") =>
    request<ReviewQueue>(
      `/api/v1/admin/entities/review?limit=80&tier=${encodeURIComponent(tier)}`
      + (status ? `&status=${encodeURIComponent(status)}` : ""),
    ),
  bulkReviewEntities: (entityIds: number[], status: string) =>
    post<{ updated: number; skipped: number[]; status: string }>(
      "/api/v1/admin/entities/review/bulk", { entity_ids: entityIds, status },
    ),
  entityQualityReport: () =>
    request<EntityQualityReport>("/api/v1/admin/entities/quality-report?limit=500"),
  attackReviewQueue: () =>
    request<AttackReviewQueue>("/api/v1/admin/attacks/review?country_code=mk&days=30&status=all&limit=80"),
  reviewAttack: (
    watchlistItemId: number,
    articleId: number,
    input: { status: "confirmed" | "rejected" | "corrected"; notes?: string },
  ) => put<Record<string, unknown>>(
    `/api/v1/admin/attacks/review/${watchlistItemId}/${articleId}`,
    input,
  ),
  searchQuality: () =>
    request<SearchQuality>("/api/v1/admin/search/quality?country_code=mk"),
  entityLexiconCoverage: () =>
    request<EntityLexiconCoverage>("/api/v1/admin/entities/lexicon-coverage?country_code=mk&limit=20"),
  addEntityToLexicon: (entityId: number) =>
    post<EntityLexiconAddResult>(`/api/v1/admin/entities/${entityId}/add-to-lexicon?country_code=mk`, {
      aliases: [],
      approve_entity: true,
    }),
  updateEntity: (entityId: number, input: EntityReviewInput) =>
    patch<Entity>(`/api/v1/admin/entities/${entityId}`, input),
  bulkHideNoiseEntities: () =>
    post<EntityBulkHideResult>("/api/v1/admin/entities/bulk-hide-noise?limit=500", {}),
  mergeLexiconAliases: () =>
    post<{ merged: number; planned: number; checked_aliases: number; actions: Array<Record<string, unknown>> }>(
      "/api/v1/admin/entities/merge-lexicon-aliases?country_code=mk&limit=100",
      {},
    ),
  mergeEntity: (entityId: number, targetEntityId: number) =>
    post<Entity>(`/api/v1/admin/entities/${entityId}/merge`, { target_entity_id: targetEntityId }),
  entityArticles: (entityId: number) =>
    request<EntityDetail>(`/api/v1/entities/${entityId}/articles?limit=12`),
  entitySentiment: (entityId: number) =>
    request<EntitySentiment>(`/api/v1/entities/${entityId}/sentiment?days=90`),
  relatedEntities: (entityId: number) =>
    request<RelatedEntity[]>(`/api/v1/entities/${entityId}/related?limit=12`),
  entityBriefing: (entityId: number) =>
    request<EntityBriefing>(`/api/v1/entities/${entityId}/briefing?days=90`),
  generateEntityBriefingReport: (entityId: number) =>
    post<ReportResponse>(`/api/v1/entities/${entityId}/briefing/report?days=90`, {}),
  trends: () => request<Trend[]>("/api/v1/trends?days=90&limit=24"),
  topicBriefing: (query: string) =>
    request<TopicBriefing>(`/api/v1/topics/briefing?q=${encodeURIComponent(query)}&country_code=mk&days=90`),
  storyClusters: (options?: { days?: number; status?: string; limit?: number }) => {
    const query = new URLSearchParams({
      country_code: "mk",
      days: String(options?.days ?? 30),
      limit: String(options?.limit ?? 24),
    });
    if (options?.status) query.set("status", options.status);
    return request<StoryCluster[]>(`/api/v1/story-clusters?${query.toString()}`);
  },
  storySpread: () => request<StorySpread>("/api/v1/story-spread?country_code=mk&days=30&limit=12"),
  rebuildStoryClusters: () => post<{ articles_considered: number; clusters_created: number; cluster_links: number }>("/api/v1/admin/story-clusters/rebuild?country_code=mk&days=30&limit=1500", {}),
  politicalRisk: () => request<PoliticalRisk>("/api/v1/risk/political?country_code=mk&days=30"),
  dailyBrief: () => request<DailyBrief>("/api/v1/briefs/daily?country_code=mk&days=1"),
  clientRisk: (clientId: number) => request<PoliticalRisk>(`/api/v1/clients/${clientId}/risk?days=30`),
  categories: () => request<CategoryStat[]>("/api/v1/categories?days=90"),
  narratives: () => request<Narrative[]>("/api/v1/narratives?days=90&country_code=mk&limit=12"),
  clientNarratives: (clientId: number) =>
    request<Narrative[]>(`/api/v1/narratives?days=90&client_id=${clientId}&limit=12`),
  sources: () => request<SourceStat[]>("/api/v1/sources/stats?days=90"),
  timeline: (dateBasis = "published") =>
    request<TimelinePoint[]>(`/api/v1/timeline/daily?days=90&date_basis=${dateBasis}`),
  alerts: () => request<Alert[]>("/api/v1/alerts"),
  /* The maintenance routes. Each takes the harmless side by default
     on the server; `dryRun`/`apply` is required here so a caller
     cannot omit it and get the real run by accident. */
  recanonicaliseEntities: (dryRun: boolean) =>
    post<RecanonicaliseReport>(
      `/api/v1/admin/entities/recanonicalize?dry_run=${dryRun}`, {},
    ),
  resolveWatchlistNames: (apply: boolean, countryCode = "mk") =>
    post<WatchlistResolveReport>(
      `/api/v1/admin/watchlist/resolve?country_code=${countryCode}&apply=${apply}`, {},
    ),
  sendDailyBriefs: (dryRun: boolean, countryCode = "mk") =>
    post<DailyBriefSendReport>(
      `/api/v1/admin/briefs/daily/send?country_code=${countryCode}&dry_run=${dryRun}`, {},
    ),
  entityReviewSummary: () =>
    request<EntityReviewSummary>("/api/v1/admin/entities/review/summary"),
  weeklyBriefSubscribers: (countryCode = "mk") =>
    request<WeeklyBriefSubscribers>(
      `/api/v1/admin/briefs/weekly/subscribers?country_code=${countryCode}`,
    ),
  composeWeeklyBrief: (countryCode = "mk") =>
    post<WeeklyBriefComposed>(
      `/api/v1/admin/briefs/weekly?country_code=${countryCode}`, {},
    ),
  /** `dryRun` is required rather than defaulted. The server defaults
   *  it to true because this is the one route that puts something in
   *  a stranger's inbox; a client that could omit it would be the
   *  thing that quietly sends. */
  sendWeeklyBrief: (dryRun: boolean, countryCode = "mk") =>
    post<WeeklyBriefSend>(
      `/api/v1/admin/briefs/weekly/send?country_code=${countryCode}&dry_run=${dryRun}`,
      {},
    ),
  /** `consent` is required by the schema and has no default, on
   *  purpose: "a pre-ticked box is not consent under the ЗЗЛП any
   *  more than it is under the GDPR", so a form that forgets it
   *  fails loudly rather than signing somebody up quietly. It is
   *  required here too, rather than defaulted, so this client cannot
   *  be the thing that forgets. */
  subscribeToWeeklyBrief: (input: {
    email: string;
    consent: true;
    language?: string;
    country_code?: string;
  }) => post<{ status: string; message: string }>(
    "/api/v1/briefs/weekly/subscribe", input,
  ),
  clientConversations: (clientId: number) =>
    request<ClientChatConversation[]>(
      `/api/v1/clients/${clientId}/chat/conversations?limit=20`,
    ),
  clientConversation: (clientId: number, conversationId: number) =>
    request<ClientChatConversation>(
      `/api/v1/clients/${clientId}/chat/conversations/${conversationId}`,
    ),
  clientAccessLog: (clientId: number) =>
    request<ClientAccessLog>(
      `/api/v1/clients/${clientId}/access-log?scope=others&limit=100`,
    ),
  unreadNotifications: (userEmail: string) =>
    request<AlertNotification[]>(
      `/api/v1/notifications/unread?user_email=${encodeURIComponent(userEmail)}`,
    ),
  alertNotifications: (alertId: number) =>
    request<AlertNotification[]>(`/api/v1/alerts/${alertId}/notifications?limit=20`),
  markNotificationRead: (notificationId: number) =>
    post<{ status: string }>(`/api/v1/notifications/${notificationId}/read`, {}),
  createAlert: (input: AlertInput) => post<Alert>("/api/v1/alerts/json", input),
  deleteAlert: (alertId: number) => request<{ status: string }>(`/api/v1/alerts/${alertId}`, { method: "DELETE" }),
  createRiskAlertSuggestion: (input: RiskAlertSuggestionInput) =>
    post<Alert>("/api/v1/alerts/from-risk-suggestion", input),
  clients: () => request<Client[]>("/api/v1/clients"),
  identityVerification: (clientId: number) =>
    request<IdentityVerification>(
      `/api/v1/admin/clients/${clientId}/identity-verification`,
    ),
  setIdentityVerification: (
    clientId: number,
    input: { verified: boolean; note?: string },
  ) =>
    post<IdentityVerification>(
      `/api/v1/admin/clients/${clientId}/identity-verification`,
      input,
    ),
  createClient: (input: ClientInput) => post<Client>("/api/v1/clients", input),
  clientDashboard: (clientId: number, days = 30) =>
    request<ClientDashboard>(`/api/v1/clients/${clientId}/dashboard?days=${days}`),
  clientSavedTopics: (clientId: number) =>
    request<SavedTopicWatch[]>(`/api/v1/clients/${clientId}/saved-topics?days=30`),
  // No window asked for: the server widens it on an account's first
  // day and uses a day after that. Pinned to days=1 here, the screen
  // told a minutes-old account "no new watchlist movement" beside a
  // dashboard showing twelve matched articles.
  clientDailyBrief: (clientId: number) =>
    request<ClientDailyBrief>(`/api/v1/clients/${clientId}/briefs/daily`),
  agencyTriage: (clientId: number, days = 7) =>
    request<AgencyTriage>(`/api/v1/clients/${clientId}/triage?days=${days}`),
  attackChanges: (clientId: number, days = 7) =>
    request<AttackChangeReport>(`/api/v1/clients/${clientId}/changes?days=${days}`),
  verificationDesk: (clientId: number, days = 7) =>
    request<VerificationDesk>(`/api/v1/clients/${clientId}/verification?days=${days}`),
  /** The brief is stored once and its prose rendered on the way
   *  out, so the language belongs on the request rather than in the
   *  stored copy. */
  weeklyBrief: (countryCode = "mk", language = "mk") =>
    request<WeeklyBrief>(
      `/api/v1/briefs/weekly?country_code=${countryCode}&language=${language}`,
    ),
  clientChat: (clientId: number, input: ClientChatInput) =>
    post<ClientChatResponse>(`/api/v1/clients/${clientId}/chat`, input),
  generateClientDailyBriefReport: (clientId: number) =>
    // Same window as the brief above, for the same reason.
    post<ReportResponse>(`/api/v1/clients/${clientId}/briefs/daily/report`, {}),
  clientUsage: (clientId: number) =>
    request<ClientUsage>(`/api/v1/clients/${clientId}/usage`),
  partyBriefing: (clientId: number, input: PartyBriefingInput) =>
    post<PartyBriefing>(`/api/v1/clients/${clientId}/party-briefing`, input),
  generatePartyBriefingReport: (clientId: number, input: PartyBriefingInput) =>
    post<ReportResponse>(`/api/v1/clients/${clientId}/party-briefing/report`, input),
  addWatchlistItem: (clientId: number, input: WatchlistItemInput) =>
    post<WatchlistItem>(`/api/v1/clients/${clientId}/watchlist`, input),
  responsePack: (clientId: number, watchlistItemId: number) =>
    request<ResponsePack>(`/api/v1/clients/${clientId}/response-pack/${watchlistItemId}?days=30`),
  attackTimeline: (clientId: number, watchlistItemId: number) =>
    request<AttackTimeline>(`/api/v1/clients/${clientId}/attack-timeline/${watchlistItemId}?days=30`),
  incidents: (clientId: number) =>
    request<Incident[]>(`/api/v1/clients/${clientId}/incidents`),
  createIncident: (clientId: number, input: IncidentInput) =>
    post<Incident>(`/api/v1/clients/${clientId}/incidents`, input),
  updateIncident: (clientId: number, incidentId: number, input: Partial<IncidentInput>) =>
    patch<Incident>(`/api/v1/clients/${clientId}/incidents/${incidentId}`, input),
  evidence: (clientId: number, incidentId: number) =>
    request<Evidence[]>(`/api/v1/clients/${clientId}/incidents/${incidentId}/evidence`),
  createEvidence: (clientId: number, incidentId: number, input: EvidenceInput) =>
    post<Evidence>(`/api/v1/clients/${clientId}/incidents/${incidentId}/evidence`, input),
  generateIncidentReport: (clientId: number, incidentId: number) =>
    post<ReportResponse>(`/api/v1/clients/${clientId}/incidents/${incidentId}/report`, {}),
  generateResponsePackReport: (clientId: number, watchlistItemId: number) =>
    post<ReportResponse>(`/api/v1/clients/${clientId}/response-pack/${watchlistItemId}/report`, {}),
  reports: (clientId?: number) =>
    request<ReportItem[]>(`/api/v1/reports?limit=20${clientId ? `&client_id=${clientId}` : ""}`),
  subscriptions: () => request<Subscription[]>("/api/v1/subscriptions?country_code=mk&limit=100"),
  createSubscription: (input: SubscriptionInput) => post<Subscription>("/api/v1/subscriptions", input),
  cancelSubscription: (subscriptionId: number) =>
    request<{ status: string }>(`/api/v1/subscriptions/${subscriptionId}`, { method: "DELETE" }),
  savedBriefings: (clientId: number) =>
    request<SavedBriefing[]>(`/api/v1/clients/${clientId}/saved-briefings?limit=30`),
  createSavedBriefing: (clientId: number, input: SavedBriefingInput) =>
    post<SavedBriefing>(`/api/v1/clients/${clientId}/saved-briefings`, input),
  savedBriefing: (clientId: number, briefingId: number) =>
    request<SavedBriefing>(`/api/v1/clients/${clientId}/saved-briefings/${briefingId}`),
  updateSavedBriefing: (clientId: number, briefingId: number, input: Partial<SavedBriefingInput>) =>
    patch<SavedBriefing>(`/api/v1/clients/${clientId}/saved-briefings/${briefingId}`, input),
  duplicateSavedBriefing: (clientId: number, briefingId: number) =>
    post<SavedBriefing>(`/api/v1/clients/${clientId}/saved-briefings/${briefingId}/duplicate`, {}),
  generateSavedBriefingReport: (clientId: number, briefingId: number) =>
    post<ReportResponse>(`/api/v1/clients/${clientId}/saved-briefings/${briefingId}/report`, {}),
  facebookPages: () => request<FacebookPageMonitor[]>("/api/v1/admin/facebook-pages"),
  createFacebookPage: (input: FacebookPageMonitorInput) =>
    post<FacebookPageMonitor>("/api/v1/admin/facebook-pages", input),
  facebookStatus: () => request<FacebookStatus>("/api/v1/admin/facebook/status?country_code=mk"),
  fetchFacebook: () => post<FacebookFetchResult>("/api/v1/admin/facebook/fetch?country_code=mk&process=true", {}),
  ingestionRuns: () => request<IngestionRun[]>("/api/v1/admin/ingestion/runs?country_code=mk&limit=5"),
  schedulerStatus: () => request<SchedulerStatus>("/api/v1/admin/scheduler/status?country_code=mk"),
  liveOps: () => request<LiveOpsStatus>("/api/v1/admin/live-ops?country_code=mk"),
  startScheduler: () => post<Record<string, unknown>>("/api/v1/admin/scheduler/start?country_code=mk&no_email=true", {}),
  stopScheduler: () => post<Record<string, unknown>>("/api/v1/admin/scheduler/stop", {}),
  runSchedulerOnce: () => post<SchedulerRunStarted>("/api/v1/admin/scheduler/run-once?country_code=mk", {}),
  ingestionRunSince: (since: string) =>
    request<IngestionRunProgress>(
      `/api/v1/admin/ingestion/run-since?country_code=mk&since=${encodeURIComponent(since)}`,
    ),
  backups: () => request<BackupStatus>("/api/v1/admin/backups"),
  createBackup: () => post<BackupItem & { status: string }>("/api/v1/admin/backups/create", {}),
  verifyBackup: (filename: string) =>
    post<BackupVerification>(
      `/api/v1/admin/backups/verify?filename=${encodeURIComponent(filename)}`, {},
    ),
  restorePlan: (filename: string) =>
    post<{ backup: string; database: string; steps: string[] }>(`/api/v1/admin/backups/restore-plan?filename=${encodeURIComponent(filename)}`, {}),
  clientBriefReadiness: () => request<ClientBriefReadiness[]>("/api/v1/admin/clients/brief-readiness?days=1"),
  sourceHealth: () => request<IngestionSourceHealth>("/api/v1/admin/ingestion/source-health?country_code=mk"),
  sourceDrilldown: (sourceName: string) =>
    request<SourceDrilldown>(`/api/v1/admin/ingestion/source-health/${encodeURIComponent(sourceName)}?country_code=mk&limit=10`),
  sourceReliability: () => request<SourceReliability>("/api/v1/admin/ingestion/source-reliability?country_code=mk&runs=5"),
  sourceConfigValidation: () => request<SourceConfigValidation>("/api/v1/admin/sources/config-validation?country_code=mk"),
  syncSourcesFromConfig: () => post<SourceSyncResult>("/api/v1/admin/sources/sync-from-config?country_code=mk", {}),
  opsFixQueue: () => request<OpsFixQueue>("/api/v1/admin/ops/fix-queue?country_code=mk&limit=25"),
  updateSource: (sourceId: number, input: SourceUpdateInput) =>
    patch<SourceStat>(`/api/v1/admin/sources/${sourceId}`, input),
  sourcePreflight: (sourceId: number) =>
    post<ScraperPreflight>(`/api/v1/admin/sources/${sourceId}/scraper-preflight?max_articles=3`, {}),
  scraperPreflight: () =>
    post<{ country_code: string; summary: Record<string, number>; sources: ScraperPreflight[] }>(
      "/api/v1/admin/scrapers/preflight?country_code=mk&max_sources=6&max_articles=2",
      {},
    ),
  launchChecklist: () => request<LaunchChecklist>("/api/v1/admin/launch-checklist?country_code=mk"),
  // The audit panel and its "Exclude Flagged" button must agree on scope.
  // They did not: the panel listed 12 scraped articles while the button
  // swept 25 across every ingestion method, so an operator could click
  // next to "0 flagged" and exclude articles they had never been shown.
  articleQuality: () =>
    request<ArticleQualityAudit>(`/api/v1/admin/article-quality?country_code=mk&${ARTICLE_AUDIT_SCOPE}`),
  updateArticleQuality: (articleId: number, input: ArticleQualityReviewInput) =>
    patch<Article>(`/api/v1/admin/articles/${articleId}/quality`, input),
  bulkExcludeQualityArticles: () =>
    post<ArticleBulkExcludeResult>(
      `/api/v1/admin/articles/bulk-exclude-quality?country_code=mk&${ARTICLE_AUDIT_SCOPE}`,
      {},
    ),
  intelligenceQA: () => request<IntelligenceQA>("/api/v1/admin/intelligence-qa?country_code=mk"),
  ingestNow: () => post<IngestResult>("/api/v1/ingest/mk", {}),
  processQueue: () => post<{ processed: number; errors: number }>("/api/v1/process?batch_size=200", {}),
  legalDocuments: (q = "") =>
    request<LegalDocument[]>(`/api/v1/legal-documents?country_code=mk&limit=50${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  legalQuality: () => request<LegalQuality>("/api/v1/admin/legal/quality?country_code=mk"),
  createLegalDocument: (input: LegalDocumentInput) =>
    post<LegalDocument>("/api/v1/legal-documents", input),
  reviewLegalDocument: (documentId: number, input: LegalReviewInput) =>
    post<LegalReview>(`/api/v1/admin/legal/${documentId}/reviews`, input),
  legalReviewHistory: (documentId: number) =>
    request<LegalReview[]>(`/api/v1/admin/legal/${documentId}/reviews`),
  assignLegalReview: (documentId: number, input: LegalReviewAssignmentInput) =>
    post<LegalReviewAssignment>(`/api/v1/admin/legal/${documentId}/assignments`, input),
};
