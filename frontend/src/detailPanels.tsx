/** The two drawers: one entity in full, and one story across its sources.
 *
 *  Both exist to answer "where did this come from". The entity panel shows
 *  a person or organisation with their coverage, sentiment and connections;
 *  the cluster panel shows one story with every outlet that carried it and
 *  which of them reported it first.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { GRID, SERIES } from "./chartTheme";

import { API_BASE, api } from "./api";
import type {
  Entity,
  EntityArticle,
  EntityDetail,
  StoryCluster,
  User,
} from "./api";
import { Panel, Pill, dateLabel } from "./ui";

export function sentimentClass(value?: number | null) {
  if (value === null || value === undefined) return "neutral";
  if (value > 0.05) return "positive";
  if (value < -0.05) return "negative";
  return "neutral";
}

export function StoryClusterDetail({
  cluster,
  onClose,
  onCreateAlert,
}: {
  cluster: StoryCluster;
  onClose: () => void;
  onCreateAlert: (cluster: StoryCluster) => void;
}) {
  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="article-drawer" onClick={(event) => event.stopPropagation()}>
        <div className="panel-header">
          <div>
            <p className="eyebrow">Cross-Source Validation</p>
            <h3>{cluster.title}</h3>
          </div>
          <button className="icon-button" type="button" onClick={onClose} aria-label="Close story validation">
            X
          </button>
        </div>
        <div className="card-meta">
          <Pill tone={cluster.status === "validated" ? "green" : cluster.status === "multi_source" ? "gold" : "coral"}>
            {cluster.status.replaceAll("_", " ")}
          </Pill>
          <Pill>{cluster.original_source_count ?? cluster.source_count} original sources</Pill>
          {cluster.aggregator_source_count ? <Pill tone="gold">{cluster.aggregator_source_count} aggregator</Pill> : null}
          <Pill>{cluster.article_count} articles</Pill>
          <Pill>{cluster.high_reliability_source_count} high reliability</Pill>
          {cluster.spread_hours !== null && cluster.spread_hours !== undefined ? <Pill>{cluster.spread_hours}h spread</Pill> : null}
          <button className="text-button" type="button" onClick={() => onCreateAlert(cluster)}>
            Alert On Spread
          </button>
        </div>
        <div className="drawer-section">
          <p className="eyebrow">Validation Note</p>
          <p>{cluster.validation_explanation}</p>
          {cluster.risk_flags.length ? (
            <div className="tag-row">
              {cluster.risk_flags.map((flag) => <Pill tone="coral" key={flag}>{flag.replaceAll("_", " ")}</Pill>)}
            </div>
          ) : null}
        </div>
        <div className="drawer-section">
          <p className="eyebrow">Source Breakdown</p>
          <div className="source-list">
            {cluster.source_breakdown.map((source) => (
              <article className="source-card" key={`${cluster.id}-${source.source_id}`}>
                <div className="source-main">
                  <div>
                    <div className="card-meta">
                      <Pill tone={source.source_type === "aggregator" ? "gold" : undefined}>{source.source_type}</Pill>
                      <Pill>{source.political_leaning}</Pill>
                      <Pill tone="gold">{source.article_count} items</Pill>
                    </div>
                    <strong>{source.source_name}</strong>
                    <p>Latest: {dateLabel(source.latest_published_at)}</p>
                  </div>
                  <strong>{Math.round(source.reliability_score * 100)}%</strong>
                </div>
              </article>
            ))}
          </div>
        </div>
        <div className="drawer-section">
          <p className="eyebrow">Original Articles</p>
          <div className="draft-list">
            {cluster.articles.map((article) => (
              <article className="draft-card" key={article.article_id}>
                <div className="card-meta">
                  <Pill>{article.source_name}</Pill>
                  <Pill tone="gold">{dateLabel(article.published_at)}</Pill>
                  <Pill>{Math.round(article.similarity_score * 100)}% match</Pill>
                </div>
                <a href={article.url} target="_blank" rel="noreferrer">{article.title}</a>
              </article>
            ))}
          </div>
        </div>
      </aside>
    </div>
  );
}

export function EntityDetailPanel({
  selectedId,
  activeClientId,
  currentUser,
  staffAccess,
}: {
  selectedId?: number;
  activeClientId?: number;
  currentUser?: User;
  staffAccess: boolean;
}) {
  const queryClient = useQueryClient();
  const [copyStatus, setCopyStatus] = useState("");
  const [reportStatus, setReportStatus] = useState("");
  const [saveStatus, setSaveStatus] = useState("");
  const [alertStatus, setAlertStatus] = useState("");
  const [reviewStatus, setReviewStatus] = useState("");
  const detailQuery = useQuery({
    queryKey: ["entity-detail", selectedId],
    queryFn: () => api.entityArticles(selectedId!),
    enabled: Boolean(selectedId),
  });
  const sentimentQuery = useQuery({
    queryKey: ["entity-sentiment", selectedId],
    queryFn: () => api.entitySentiment(selectedId!),
    enabled: Boolean(selectedId),
  });
  const relatedQuery = useQuery({
    queryKey: ["entity-related", selectedId],
    queryFn: () => api.relatedEntities(selectedId!),
    enabled: Boolean(selectedId),
  });
  const briefingQuery = useQuery({
    queryKey: ["entity-briefing", selectedId],
    queryFn: () => api.entityBriefing(selectedId!),
    enabled: Boolean(selectedId),
  });

  async function copyEntityBriefing() {
    if (!briefingQuery.data?.copy_text) return;
    try {
      await navigator.clipboard.writeText(briefingQuery.data.copy_text);
      setCopyStatus("Copied briefing");
    } catch {
      setCopyStatus("Copy failed");
    }
  }

  async function exportEntityBriefing() {
    if (!selectedId) return;
    setReportStatus("Generating PDF...");
    try {
      const report = await api.generateEntityBriefingReport(selectedId);
      window.open(`${API_BASE}/api/v1/reports/${report.report_id}/download`, "_blank", "noopener,noreferrer");
      setReportStatus(`PDF ready: report #${report.report_id}`);
      queryClient.invalidateQueries({ queryKey: ["reports"] });
    } catch (error) {
      setReportStatus(error instanceof Error ? error.message : "Could not generate entity PDF");
    }
  }

  async function saveEntityBriefing() {
    if (!activeClientId || !briefingQuery.data) {
      setSaveStatus("Select a client before saving an entity dossier.");
      return;
    }
    const briefing = briefingQuery.data;
    setSaveStatus("Saving dossier...");
    try {
      await api.createSavedBriefing(activeClientId, {
        briefing_type: "entity_dossier",
        title: `Entity Dossier - ${briefing.entity.name}`,
        country_code: "mk",
        topic: briefing.entity.name,
        entity_id: briefing.entity.id,
        payload: briefing as unknown as Record<string, unknown>,
        source_article_ids: briefing.source_articles.map((article) => article.id),
        confidence: {
          source_count: briefing.source_coverage.length,
          article_count: briefing.source_articles.length,
          sentiment: briefing.sentiment.label,
          story_clusters: briefing.story_clusters.length,
        },
      });
      setSaveStatus("Dossier saved to client briefing history.");
      queryClient.invalidateQueries({ queryKey: ["saved-briefings", activeClientId] });
    } catch (error) {
      setSaveStatus(error instanceof Error ? error.message : "Could not save dossier");
    }
  }

  async function createEntityAlert(alertMode: "mention" | "negative" | "story_spread") {
    const entity = briefingQuery.data?.entity ?? detailQuery.data?.entity;
    if (!entity) return;
    setAlertStatus("Creating entity alert...");
    const criteria = alertMode === "story_spread"
      ? { entity_id: entity.id, min_sources: 2, source: "entity_dossier" }
      : alertMode === "negative"
        ? { entity_id: entity.id, sentiment_below: -0.05, attack_language: true, source: "entity_dossier" }
        : { entity_id: entity.id, source: "entity_dossier" };
    try {
      await api.createAlert({
        name: `${entity.name}: ${alertMode.replaceAll("_", " ")}`,
        user_email: currentUser?.email || "admin@newsintel.local",
        alert_type: alertMode === "story_spread" ? "story_spread" : "entity",
        channel: "in_app",
        criteria,
        country_code: "mk",
        cooldown_minutes: alertMode === "mention" ? 120 : 30,
      });
      setAlertStatus("Entity alert created.");
      queryClient.invalidateQueries({ queryKey: ["alerts"] });
    } catch (error) {
      setAlertStatus(error instanceof Error ? error.message : "Could not create alert");
    }
  }

  async function updateSelectedEntity(status: "approved" | "hidden" | "needs_review") {
    const entity = detailQuery.data?.entity;
    if (!entity) return;
    setReviewStatus("Updating entity...");
    try {
      await api.updateEntity(entity.id, {
        status,
        review_notes: status === "hidden"
          ? "Hidden from entity dossier because it was marked as noise."
          : status === "approved"
            ? "Approved from entity dossier."
            : "Marked for manual review from entity dossier.",
      });
      setReviewStatus(status === "hidden" ? "Entity hidden." : status === "approved" ? "Entity approved." : "Entity marked for review.");
      queryClient.invalidateQueries({ queryKey: ["entities"] });
      queryClient.invalidateQueries({ queryKey: ["entity-detail", selectedId] });
      queryClient.invalidateQueries({ queryKey: ["entity-briefing", selectedId] });
    } catch (error) {
      setReviewStatus(error instanceof Error ? error.message : "Could not update entity");
    }
  }

  if (!selectedId) {
    return (
      <Panel title="Entity Inspector" eyebrow="Coverage" className="entity-detail">
        <div className="empty-state">Select an entity to inspect coverage, sentiment, and recent mentions.</div>
      </Panel>
    );
  }

  if (detailQuery.isLoading) {
    return (
      <Panel title="Entity Inspector" eyebrow="Coverage" className="entity-detail">
        <div className="empty-state">Loading entity coverage...</div>
      </Panel>
    );
  }

  const detail = detailQuery.data;
  if (!detail) {
    return (
      <Panel title="Entity Inspector" eyebrow="Coverage" className="entity-detail">
        <div className="empty-state">Entity details are unavailable.</div>
      </Panel>
    );
  }

  const sentiment = sentimentQuery.data;
  const briefing = briefingQuery.data;
  const score = sentiment?.overall_sentiment ?? 0;
  const timeline = briefing?.mention_timeline ?? [];
  const sourceCoverage = briefing?.source_coverage ?? [];
  const history = briefing?.history;

  return (
    <Panel
      title={detail.entity.name}
      eyebrow={detail.entity.entity_type}
      className="entity-detail"
      action={
        <div className="topbar-actions">
          <button className="text-button" onClick={copyEntityBriefing} disabled={!briefing?.copy_text}>
            Copy
          </button>
          <button className="text-button" onClick={exportEntityBriefing}>
            <FileText size={14} /> PDF
          </button>
          <button className="text-button" onClick={saveEntityBriefing} disabled={!activeClientId || !briefing}>
            Save
          </button>
          <Pill tone="gold">{detail.entity.total_mentions} mentions</Pill>
        </div>
      }
    >
      {briefing ? (
        <div className="dossier-hero">
          <div>
            <p className="eyebrow">Entity Dossier</p>
            <h3>{briefing.headline}</h3>
            <p>{briefing.summary}</p>
          </div>
          <div className="dossier-facts">
            <Pill>{dateLabel(detail.entity.first_seen_at)} first seen</Pill>
            <Pill>{dateLabel(detail.entity.last_seen_at)} last seen</Pill>
            <Pill tone={sentimentClass(briefing.sentiment.score)}>
              {briefing.sentiment.label} {briefing.sentiment.score.toFixed(2)}
            </Pill>
          </div>
          {copyStatus || reportStatus ? <p className="muted">{copyStatus || reportStatus}</p> : null}
          {saveStatus || alertStatus || reviewStatus ? <p className="muted">{saveStatus || alertStatus || reviewStatus}</p> : null}
        </div>
      ) : null}

      <div className="related-strip">
        <p className="eyebrow">Entity Actions</p>
        <div className="tag-row">
          <button className="text-button" type="button" onClick={() => createEntityAlert("mention")}>
            Alert Mentions
          </button>
          <button className="text-button" type="button" onClick={() => createEntityAlert("negative")}>
            Alert Negative
          </button>
          <button className="text-button" type="button" onClick={() => createEntityAlert("story_spread")}>
            Alert Story Spread
          </button>
          {staffAccess ? (
            <>
              <button className="text-button" type="button" onClick={() => updateSelectedEntity("approved")}>
                Approve
              </button>
              <button className="text-button" type="button" onClick={() => updateSelectedEntity("needs_review")}>
                Review
              </button>
              <button className="text-button" type="button" onClick={() => updateSelectedEntity("hidden")}>
                Hide Noise
              </button>
            </>
          ) : null}
        </div>
      </div>

      <div className="sentiment-card">
        <div>
          <p className="eyebrow">Sentiment</p>
          <strong className={sentimentClass(score)}>
            {sentiment?.sentiment_label ?? "neutral"} ({score.toFixed(2)})
          </strong>
        </div>
        <div className="sentiment-meter">
          <span style={{ width: `${Math.max(4, Math.min(100, (score + 1) * 50))}%` }} />
        </div>
      </div>

      {/* Where this dossier's memory ends. The timeline below shows the
          requested window, which reads as a finding about that window
          whether or not the archive covers it. */}
      {history ? (
        <div className="drawer-section">
          <div className="card-meta">
            <Pill tone={history.depth === "deep" ? "green" : history.depth === "none" ? "coral" : "gold"}>
              {history.depth === "none" ? "nothing stored"
                : history.depth === "shallow" ? "recent only"
                : history.depth === "partial" ? `${history.months_held} months held`
                : `${history.months_held} months held`}
            </Pill>
            {history.sparse_years.length ? (
              <Pill tone="gold">{`thin: ${history.sparse_years.join(", ")}`}</Pill>
            ) : null}
            <Pill tone={history.can_support_first_time_claim ? "green" : "coral"}>
              {history.can_support_first_time_claim ? "can say 'not since'" : "cannot say 'first time'"}
            </Pill>
          </div>
          <p className="eyebrow">What We Hold On This Name</p>
          <p>{history.headline}</p>
          <p className="muted">{history.first_time_reason}</p>
          {history.by_year.length > 1 ? (
            <div className="tag-row">
              {history.by_year.map((row) => (
                <Pill key={row.year} tone={row.mentions ? "default" : "coral"}>
                  {`${row.year}: ${row.mentions}`}
                </Pill>
              ))}
            </div>
          ) : null}
          <p className="muted">{history.note}</p>
        </div>
      ) : null}

      {timeline.length ? (
        <div className="mini-chart">
          <p className="eyebrow">Mention Timeline</p>
          <ResponsiveContainer width="100%" height={170}>
            <BarChart data={timeline}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="date" tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
              <YAxis width={30} tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
              <Tooltip />
              <Bar dataKey="mentions" fill={SERIES[0]} radius={[4, 4, 0, 0]} maxBarSize={24} />
              <Bar dataKey="article_count" fill={SERIES[1]} radius={[4, 4, 0, 0]} maxBarSize={24} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      ) : null}

      {sentiment?.timeline?.length ? (
        <div className="mini-chart">
          <p className="eyebrow">Sentiment Trend</p>
          <ResponsiveContainer width="100%" height={170}>
            <LineChart data={sentiment.timeline}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="date" tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
              <YAxis width={30} tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
              <Tooltip />
              <Line type="monotone" dataKey="avg_sentiment" stroke={SERIES[0]} strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      ) : null}

      {relatedQuery.data?.length ? (
        <div className="related-strip">
          <p className="eyebrow">Often Mentioned Together</p>
          <div className="tag-row">
            {relatedQuery.data.map((entity) => (
              <Pill key={entity.entity_id} tone="gold">
                {entity.name} · {entity.shared_articles}
              </Pill>
            ))}
          </div>
        </div>
      ) : null}

      {sourceCoverage.length ? (
        <div className="related-strip">
          <p className="eyebrow">Source Coverage</p>
          <div className="tag-row">
            {sourceCoverage.slice(0, 10).map((source) => (
              <Pill key={source.source_name}>
                {source.source_name} - {source.article_count} articles
              </Pill>
            ))}
          </div>
        </div>
      ) : null}

      {briefing?.story_clusters?.length ? (
        <div className="related-strip">
          <p className="eyebrow">Story Clusters Involving This Entity</p>
          <div className="draft-list">
            {briefing.story_clusters.slice(0, 5).map((cluster) => (
              <article className="draft-card" key={`entity-cluster-${cluster.id}`}>
                <div className="card-meta">
                  <Pill tone={cluster.status === "validated" ? "green" : cluster.status === "multi_source" ? "gold" : "coral"}>
                    {cluster.status.replaceAll("_", " ")}
                  </Pill>
                  <Pill>{cluster.source_count} sources</Pill>
                  <Pill>{cluster.article_count} articles</Pill>
                  <Pill>{cluster.high_reliability_source_count} high reliability</Pill>
                </div>
                <strong>{cluster.title}</strong>
                <p>{cluster.validation_explanation}</p>
              </article>
            ))}
          </div>
        </div>
      ) : null}

      {briefing?.evidence_brief?.length ? (
        <div className="related-strip">
          <p className="eyebrow">Evidence Brief</p>
          <div className="evidence-list">
            {briefing.evidence_brief.slice(0, 4).map((item) => (
              <article className="draft-card" key={`${item.article_id}-${item.source_name}`}>
                <div className="card-meta">
                  <Pill>{item.source_name}</Pill>
                  <Pill tone="gold">{dateLabel(item.published_at)}</Pill>
                </div>
                <a className="article-title" href={item.url} target="_blank" rel="noreferrer">
                  {item.claim}
                </a>
                <p>{item.use_in_briefing}</p>
              </article>
            ))}
          </div>
        </div>
      ) : null}

      {briefing?.recommended_actions?.length ? (
        <div className="related-strip">
          <p className="eyebrow">Verification Notes</p>
          <ul className="response-list">
            {briefing.recommended_actions.map((action) => (
              <li key={action}>{action}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <div className="article-list compact">
        {detail.articles.map((article: EntityArticle) => (
          <article className="article-card" key={article.article_id}>
            <div className="card-meta">
              <Pill>{article.source_name}</Pill>
              <Pill tone="gold">{dateLabel(article.published_at)}</Pill>
              {article.sentiment !== null && article.sentiment !== undefined ? (
                <Pill tone={sentimentClass(article.sentiment)}>{article.sentiment.toFixed(2)}</Pill>
              ) : null}
            </div>
            <a className="article-title" href={article.url} target="_blank" rel="noreferrer">
              {article.title}
            </a>
            <p>{article.context || "No context snippet available."}</p>
          </article>
        ))}
      </div>
    </Panel>
  );
}
