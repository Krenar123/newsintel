/** The repeated list items: one article, one source, one risk, one alert.
 *
 *  Each takes a record and optional callbacks and renders it the same way
 *  everywhere it appears, so a source's reliability or a risk's severity
 *  reads identically on the overview, in a client workspace and in a drawer.
 */
import { useState, type ReactNode } from "react";
import type {
  Alert,
  Article,
  Client,
  ClientDashboard,
  Entity,
  FacebookPageMonitor,
  Incident,
  Narrative,
  SourceStat,
  Trend,
} from "./api";
import { useLanguage } from "./language";
import { Pill, dateLabel, severityTone } from "./ui";

export function ArticleCard({ article, onInspect }: { article: Article; onInspect?: (article: Article) => void }) {
  const summary = article.summaries?.[0]?.text || "No summary available yet.";

  return (
    <article className="article-card">
      <div className="card-meta">
        <Pill>{article.source_name}</Pill>
        <Pill tone="green">{article.ingestion_method}</Pill>
        {article.platform ? <Pill tone="green">{article.platform}</Pill> : null}
        <Pill tone="gold">Published {dateLabel(article.published_at)}</Pill>
        <Pill tone="default">Fetched {dateLabel(article.fetched_at)}</Pill>
        <Pill>{article.language}</Pill>
      </div>
      <a className="article-title" href={article.url} target="_blank" rel="noreferrer">
        {article.title}
      </a>
      <p>{summary}</p>
      <div className="tag-row">
        {/* A category is what the article is about, not a warning. */}
        {article.categories.slice(0, 3).map((category) => (
          <Pill key={`${article.id}-${category.category}`} tone="neutral">
            {category.category}
          </Pill>
        ))}
        {article.entities.slice(0, 5).map((entity) => (
          <Pill key={`${article.id}-${entity.entity_id}`}>{entity.name}</Pill>
        ))}
        {onInspect ? (
          <button className="text-button" onClick={() => onInspect(article)}>
            Inspect
          </button>
        ) : null}
      </div>
    </article>
  );
}

export function EntityRows({
  entities,
  selectedId,
  onSelect,
}: {
  entities: Entity[];
  selectedId?: number;
  onSelect: (id: number) => void;
}) {
  if (!entities.length) return <div className="empty-state">No entities match the current filters.</div>;

  return (
    <div className="entity-table">
      {entities.map((entity) => (
        <button
          className={`entity-row ${selectedId === entity.id ? "is-active" : ""}`}
          key={entity.id}
          onClick={() => onSelect(entity.id)}
        >
          <strong>{entity.name}</strong>
          <div className="card-meta">
            <Pill>{entity.entity_type}</Pill>
            <Pill tone="gold">{entity.total_mentions} mentions</Pill>
          </div>
        </button>
      ))}
    </div>
  );
}

export function TrendCard({ trend }: { trend: Trend }) {
  return (
    <article className="trend-card">
      <div>
        <div className="card-meta">
          <Pill>{trend.entity_type}</Pill>
          <Pill tone="green">{trend.trend_direction}</Pill>
        </div>
        <h3>{trend.name}</h3>
        <p>
          {trend.recent_mentions} mentions across {trend.recent_articles} recent articles. Previous period:{" "}
          {trend.previous_mentions}.
        </p>
      </div>
      <div className="trend-score">{trend.trend_score.toFixed(1)}</div>
    </article>
  );
}

/** A rule's criteria, as a sentence rather than as its JSON.
 *
 *  The client's own Alerts page printed `JSON.stringify(alert.criteria)`
 *  -- braces, quotes and the internal `client_id` -- to the person
 *  paying to be monitored. A rule nobody can read is a rule nobody can
 *  check, and `client_id` is plumbing, not something the client set.
 */
export function criteriaSentence(
  criteria: Record<string, unknown>,
  t: (key: string, vars?: Record<string, string | number>) => string,
): string {
  const parts: string[] = [];
  const list = (value: unknown) =>
    Array.isArray(value) && value.length ? value.join(", ") : null;

  const keywords = list(criteria.keywords);
  if (keywords) parts.push(t("found.criteriaAny", { values: keywords }));
  const entities = list(criteria.entity_names ?? criteria.entities);
  if (entities) parts.push(t("found.criteriaNaming", { values: entities }));
  const sources = list(criteria.sources ?? criteria.source_names);
  if (sources) parts.push(t("found.criteriaIn", { values: sources }));
  if (typeof criteria.sentiment_below === "number") {
    parts.push(t("found.criteriaNegative"));
  }
  // Anything this does not have words for is still shown, by key, so a
  // rule with an unusual shape is not silently reported as empty.
  const described = new Set([
    "keywords", "entity_names", "entities", "sources", "source_names",
    "sentiment_below", "client_id", "watchlist_item_id", "country_code",
  ]);
  for (const [key, value] of Object.entries(criteria)) {
    if (described.has(key) || value === null || value === undefined) continue;
    parts.push(`${key.replaceAll("_", " ")}: ${String(value)}`);
  }
  return parts.length ? parts.join(" \u00b7 ") : t("found.criteriaNone");
}

export function AlertCard({
  alert,
  onDeactivate,
  history,
}: {
  alert: Alert;
  onDeactivate?: (alertId: number) => void;
  /** What this rule has found, rendered only once asked for.
   *  A rule with no record of its own firings is a promise with
   *  nothing behind it. */
  history?: ReactNode;
}) {
  const { t } = useLanguage();
  const [showHistory, setShowHistory] = useState(false);
  return (
    <article className="alert-card">
      <div className="card-meta">
        <Pill>{alert.alert_type}</Pill>
        <Pill tone="gold">{alert.channel}</Pill>
        <Pill tone={alert.is_active ? "green" : "coral"}>{alert.is_active ? "active" : "inactive"}</Pill>
      </div>
      <h3>{alert.name}</h3>
      <p>{criteriaSentence(alert.criteria, t)}</p>
      <div className="alert-card-actions">
        {history ? (
          <button
            className="text-button"
            type="button"
            onClick={() => setShowHistory((open) => !open)}
          >
            {showHistory ? t("found.hide") : t("found.show")}
          </button>
        ) : null}
        {alert.is_active && onDeactivate ? (
          <button className="text-button" type="button" onClick={() => onDeactivate(alert.id)}>
            Deactivate
          </button>
        ) : null}
      </div>
      {showHistory ? history : null}
    </article>
  );
}

export function SourceCard({ source }: { source: SourceStat }) {
  const processedRatio = source.article_count
    ? Math.round((source.processed_count / source.article_count) * 100)
    : 0;

  return (
    <article className="source-card">
      <div className="source-main">
        <div>
          <div className="card-meta">
            <Pill>{source.language || "unknown"}</Pill>
            <Pill tone="gold">{source.source_type}</Pill>
            <Pill tone={source.is_active ? "green" : "coral"}>
              {source.is_active ? "active" : "inactive"}
            </Pill>
          </div>
          <a href={source.url} target="_blank" rel="noreferrer">
            {source.name}
          </a>
        </div>
        <strong>{source.article_count}</strong>
      </div>
      <div className="source-bars">
        <div>
          <span>Processed</span>
          <b>{processedRatio}%</b>
        </div>
        <div className="sentiment-meter">
          <span style={{ width: `${Math.max(3, processedRatio)}%` }} />
        </div>
      </div>
      <p>
        Latest article: {dateLabel(source.latest_article_at)}
        {source.ownership ? ` · ${source.ownership}` : ""}
      </p>
    </article>
  );
}

export function ClientCard({
  client,
  selected,
  onSelect,
}: {
  client: Client;
  selected: boolean;
  onSelect: (id: number) => void;
}) {
  return (
    <button className={`client-card ${selected ? "is-active" : ""}`} onClick={() => onSelect(client.id)}>
      <div className="card-meta">
        <Pill tone="green">{client.plan}</Pill>
        <Pill>{client.client_type}</Pill>
      </div>
      <strong>{client.name}</strong>
      <span>{client.email || client.country_code.toUpperCase()}</span>
    </button>
  );
}

export function RiskCard({
  item,
  onResponsePack,
  onTimeline,
  onSaveCase,
  onCreateAlert,
  researchMode = false,
  readerMode = false,
}: {
  item: ClientDashboard["risk_items"][number];
  /** A newsroom or analyst desk: the pack is an evidence trail to
      read, not a reply to send. */
  researchMode?: boolean;
  /** Someone reading the news from abroad. They have no reputation to
      defend and no case file to open, and were being offered both. */
  readerMode?: boolean;
  onResponsePack?: (watchlistItemId: number) => void;
  onTimeline?: (watchlistItemId: number) => void;
  onSaveCase?: (watchlistItemId: number) => void;
  onCreateAlert?: (watchlistItemId: number) => void;
}) {
  const tone = severityTone(item.severity);
  return (
    <article className="alert-card">
      <div className="card-meta">
        <Pill tone={tone}>{item.severity}</Pill>
        <Pill>{item.item_type}</Pill>
        {item.response_assist_enabled && !readerMode ? (
          <Pill tone="green">{researchMode ? "evidence tools" : "response assist"}</Pill>
        ) : null}
      </div>
      <h3>{item.label}</h3>
      <p>{item.recommended_action}</p>
      <div className="card-meta">
        <Pill>{item.article_count} matches</Pill>
        <Pill>{item.source_count} sources</Pill>
        {/* Zero of something is not an alarm. "0 attack signals" in
            coral read as a warning on every quiet row.

            "Signals" also named nothing that was being counted. The
            number is attacking articles; the theme chips below it count
            the same article once per theme it carries, so they routinely
            sum higher -- five reports tagged corruption and competence
            showed as "5 attack signals" over "corruption · 5" and
            "competence · 5", and adding them to ten is the obvious
            reading. Say which unit each one is in. */}
        {readerMode ? null : (
          <Pill tone={item.attack_count ? "coral" : undefined}>
            {item.attack_count} attacking {item.attack_count === 1 ? "report" : "reports"}
          </Pill>
        )}
        {/* Without this the card read "0 attacking reports" beside a
            sentence accusing the client of something, because the count
            above requires a speaker we may name and these have none. */}
        {!readerMode && (item.unattributed_attack_count ?? 0) > 0 ? (
          <Pill tone="coral">
            {item.unattributed_attack_count} unattributed
          </Pill>
        ) : null}
        {onResponsePack && !readerMode ? (
          <button className="text-button" onClick={() => onResponsePack(item.watchlist_item_id)}>
            {researchMode ? "Evidence Pack" : "Response Pack"}
          </button>
        ) : null}
        {onTimeline ? (
          <button className="text-button" onClick={() => onTimeline(item.watchlist_item_id)}>
            Timeline
          </button>
        ) : null}
        {onSaveCase && !readerMode ? (
          <button className="text-button" onClick={() => onSaveCase(item.watchlist_item_id)}>
            Save Case
          </button>
        ) : null}
        {onCreateAlert ? (
          <button className="text-button" onClick={() => onCreateAlert(item.watchlist_item_id)}>
            Create Alert
          </button>
        ) : null}
      </div>
      {item.attack_categories && Object.keys(item.attack_categories).length ? (
        <div className="drawer-section">
          <p className="eyebrow">Themes in those reports — one report can carry several</p>
          <div className="tag-row">
            {Object.entries(item.attack_categories).map(([category, count]) => (
              <Pill key={category} tone="gold">{category.replaceAll("_", " ")} · {count}</Pill>
            ))}
          </div>
        </div>
      ) : null}
    </article>
  );
}

export function IncidentCard({
  incident,
  onOpen,
}: {
  incident: Incident;
  onOpen?: (incident: Incident) => void;
}) {
  const tone = incident.severity === "critical" || incident.severity === "high" ? "coral" : "gold";
  return (
    <article className="alert-card">
      <div className="card-meta">
        <Pill tone={tone}>{incident.severity}</Pill>
        <Pill>{incident.status}</Pill>
        <Pill tone="gold">{dateLabel(incident.created_at)}</Pill>
      </div>
      <h3>{incident.title}</h3>
      <p>{incident.summary || "No summary saved."}</p>
      {onOpen ? (
        <button className="text-button" onClick={() => onOpen(incident)}>
          Open Case
        </button>
      ) : null}
    </article>
  );
}

export function NarrativeCard({ narrative }: { narrative: Narrative }) {
  return (
    <article className="trend-card">
      <div>
        <div className="card-meta">
          <Pill tone="gold">{narrative.article_count} items</Pill>
          <Pill>{narrative.source_count} sources</Pill>
        </div>
        <h3>{narrative.narrative.replaceAll("_", " ")}</h3>
        {narrative.examples[0] ? (
          <a className="article-title" href={narrative.examples[0].url} target="_blank" rel="noreferrer">
            {narrative.examples[0].source_name}: {narrative.examples[0].title}
          </a>
        ) : null}
      </div>
      <div className="trend-score">{narrative.article_count}</div>
    </article>
  );
}

export function FacebookPageCard({ page }: { page: FacebookPageMonitor }) {
  return (
    <article className="source-card">
      <div className="source-main">
        <div>
          <div className="card-meta">
            <Pill tone="gold">{page.monitor_type}</Pill>
            <Pill>{page.language}</Pill>
            <Pill tone={page.is_active ? "green" : "coral"}>
              {page.is_active ? "active" : "inactive"}
            </Pill>
          </div>
          <a href={page.url} target="_blank" rel="noreferrer">
            {page.name}
          </a>
        </div>
        <strong>{Math.round(page.reliability_score * 100)}%</strong>
      </div>
      <p>
        Handle: {page.page_handle || page.page_id || "auto from URL"}
        {page.last_fetched_at ? ` · Last fetched ${dateLabel(page.last_fetched_at)}` : ""}
      </p>
    </article>
  );
}
