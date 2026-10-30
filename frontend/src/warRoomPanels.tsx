/** The war room's read-outs.
 *
 *  This view is a dashboard over everything -- risk, stories, sources,
 *  the scheduler, the daily brief -- so it reads more of the page's data
 *  than any other. That is the nature of the screen, not a coupling to
 *  undo: the fix is for each panel to say what it needs, rather than one
 *  component taking two dozen props because the view it sits in does.
 *
 *  The grid that lays these out stays in App. Composition is what a view
 *  is for; these are the pieces it composes.
 */
import { Activity, Bell, Brain, CircleDot, FileText, Globe2, Newspaper, Search, ShieldCheck, UsersRound } from "lucide-react";

import type {
  ClientDashboard,
  DailyBrief,
  IntelligenceQA,
  LaunchChecklist,
  PoliticalRisk,
  SchedulerStatus,
  SourceReliability,
  StoryCluster,
  StorySpread,
} from "./api";
import type { View } from "./views";
import { Metric, Panel, Pill, dateLabel } from "./ui";

export function WarRoomIntelligenceQA({ intelligenceQAData }: { intelligenceQAData?: IntelligenceQA }) {
  return (
    <Panel
      eyebrow="Intelligence QA"
      title="Demo Readiness Score"
      action={<Pill tone={(intelligenceQAData?.score ?? 0) >= 80 ? "green" : "gold"}>
        {intelligenceQAData?.score ?? "-"} / 100
      </Pill>}
    >
      {intelligenceQAData ? (
        <div className="stack">
          <div className="tag-row">
            <Pill tone={intelligenceQAData.status === "demo_ready" ? "green" : "gold"}>
              {intelligenceQAData.status.replaceAll("_", " ")}
            </Pill>
            <Pill>{dateLabel(intelligenceQAData.generated_at)}</Pill>
          </div>
          <div className="source-list">
            {intelligenceQAData.checks.map((check) => (
              <article className="source-card" key={`qa-${check.key}`}>
                <div className="source-main">
                  <div>
                    <div className="card-meta">
                      <Pill tone={check.status === "pass" ? "green" : check.status === "fail" ? "coral" : "gold"}>{check.status}</Pill>
                    </div>
                    <strong>{check.label}</strong>
                    <p>{check.detail}</p>
                    {check.status !== "pass" ? <p className="muted">{check.recommendation}</p> : null}
                  </div>
                </div>
              </article>
            ))}
          </div>
        </div>
      ) : (
        <div className="empty-state">Intelligence QA is loading.</div>
      )}
    </Panel>
  );
}

/** The same checks the admin page lists, laid out for a room with a
 *  projector rather than for an operator working through them. */
export function WarRoomGateChecks({ launchChecklistData }: { launchChecklistData?: LaunchChecklist }) {
  return (
    <Panel eyebrow="Launch Checklist" title="Pilot Gate Checks" className="span-2">
      <div className="brief-grid checklist-grid">
        {launchChecklistData?.checks.map((check) => (
          <article className="brief-item" key={`demo-${check.key}`}>
            <Pill tone={check.status === "pass" ? "green" : check.status === "manual" ? "gold" : "coral"}>
              {check.status}
            </Pill>
            <strong>{check.label}</strong>
            <p>{check.detail}</p>
          </article>
        )) || <div className="empty-state">Launch checklist is loading.</div>}
      </div>
    </Panel>
  );
}

export function WarRoomRunbook({
  onOpenSearch,
  onOpenView,
  onOpenBriefs,
}: {
  onOpenSearch: () => void;
  onOpenView: (view: View) => void;
  onOpenBriefs: () => void;
}) {
  return (
    <Panel eyebrow="Onboarding" title="Sales Demo Runbook" className="span-2">
      <div className="brief-grid">
        <article className="brief-item">
          <Search size={20} />
          <strong>1. Topic intelligence</strong>
          <p>Search a Cyrillic or Latin term, then show source spread and evidence.</p>
          <button className="text-button" type="button" onClick={onOpenSearch}>
            Open Search
          </button>
        </article>
        <article className="brief-item">
          <CircleDot size={20} />
          <strong>2. Story validation</strong>
          <p>Open a cross-source story and explain single-source vs validated coverage.</p>
          <button className="text-button" type="button" onClick={() => onOpenView("stories")}>
            Open Stories
          </button>
        </article>
        <article className="brief-item">
          <UsersRound size={20} />
          <strong>3. Entity dossier</strong>
          <p>Show timeline, sentiment, sources, connected entities, alerts, and PDF.</p>
          <button className="text-button" type="button" onClick={() => onOpenView("entities")}>
            Open Entities
          </button>
        </article>
        <article className="brief-item">
          <FileText size={20} />
          <strong>4. Party briefing</strong>
          <p>Generate a source-grounded press briefing with legal and verification guardrails.</p>
          <button className="text-button" type="button" onClick={onOpenBriefs}>
            Open War Room
          </button>
        </article>
      </div>
    </Panel>
  );
}

export function WarRoomExecutiveBrief({
  dailyBriefData,
  politicalRiskData,
  storyClusterData,
  clientDash,
}: {
  dailyBriefData?: DailyBrief;
  politicalRiskData?: PoliticalRisk;
  storyClusterData: StoryCluster[];
  clientDash?: ClientDashboard;
}) {
  return (
    <Panel eyebrow="Demo Brief" title="Executive War Room" className="span-2">
      <div className="stack">
        <h3>{dailyBriefData?.headline || "North Macedonia intelligence brief"}</h3>
        <div className="brief-grid">
          <article className="brief-item">
            <ShieldCheck size={20} />
            <strong>Risk posture</strong>
            <p>{politicalRiskData?.drivers[0] || "Risk score is loading from stored coverage."}</p>
          </article>
          <article className="brief-item">
            <CircleDot size={20} />
            <strong>Story validation</strong>
            <p>
              {storyClusterData[0]
                ? `${storyClusterData[0].title} is reported by ${storyClusterData[0].original_source_count ?? storyClusterData[0].source_count} original sources.`
                : "No validated story cluster loaded yet."}
            </p>
          </article>
          <article className="brief-item">
            <UsersRound size={20} />
            <strong>Client focus</strong>
            <p>
              {clientDash?.risk_items[0]
                ? `${clientDash.risk_items[0].label}: ${clientDash.risk_items[0].recommended_action}`
                : "Client watchlist is ready for political figures, parties, agencies, and media analysts."}
            </p>
          </article>
        </div>
        <div className="tag-row">
          {(dailyBriefData?.recommended_actions ?? [
            "Verify sourced claims before response.",
            "Use source attribution in public statements.",
            "Monitor cross-source spread before escalation.",
          ]).slice(0, 4).map((action) => (
            <Pill tone="gold" key={action}>{action}</Pill>
          ))}
        </div>
      </div>
    </Panel>
  );
}

export function WarRoomSpreadRadar({
  storySpreadData,
  onSelectCluster,
}: {
  storySpreadData?: StorySpread;
  onSelectCluster: (cluster: StoryCluster) => void;
}) {
  return (
    <Panel
      eyebrow="Story Spread"
      title="Spread Radar"
      action={<Pill tone={storySpreadData?.summary.validated ? "green" : "gold"}>
        {storySpreadData?.summary.validated ?? 0} validated
      </Pill>}
    >
      {storySpreadData ? (
        <div className="stack">
          <div className="metric-grid compact-metrics">
            <Metric label="Multi-source" value={storySpreadData.summary.multi_source} caption="original portals" icon={Globe2} />
            <Metric label="Aggregator" value={storySpreadData.summary.aggregator_indexed} caption="indexed spread" icon={Activity} />
            <Metric label="Single-source" value={storySpreadData.summary.single_source} caption="verify first" icon={Bell} />
          </div>
          <div className="source-list">
            {storySpreadData.stories.slice(0, 5).map((cluster) => (
              <article className="source-card" key={`spread-${cluster.id}`}>
                <div className="source-main">
                  <div>
                    <div className="card-meta">
                      <Pill tone={cluster.status === "validated" ? "green" : cluster.status === "multi_source" ? "gold" : "coral"}>
                        {(cluster.spread_label || cluster.status).replaceAll("_", " ")}
                      </Pill>
                      <Pill>{cluster.original_source_count ?? cluster.source_count} original</Pill>
                      {cluster.aggregator_source_count ? <Pill tone="gold">{cluster.aggregator_source_count} aggregator</Pill> : null}
                      {cluster.spread_velocity !== undefined ? <Pill>{cluster.spread_velocity}/h</Pill> : null}
                    </div>
                    <strong>{cluster.title}</strong>
                    <p>{cluster.validation_explanation}</p>
                  </div>
                  <button className="text-button" type="button" onClick={() => onSelectCluster(cluster)}>
                    Inspect
                  </button>
                </div>
              </article>
            ))}
          </div>
        </div>
      ) : (
        <div className="empty-state">Story spread loads after clusters are built.</div>
      )}
    </Panel>
  );
}

export function WarRoomReliability({
  sourceReliabilityData,
}: {
  sourceReliabilityData?: SourceReliability;
}) {
  return (
    <Panel
      eyebrow="Source Trust"
      title="Reliability Scorecard"
      action={<Pill tone={(sourceReliabilityData?.summary.average_score ?? 0) >= 70 ? "green" : "gold"}>
        {sourceReliabilityData?.summary.average_score ?? "-"} avg
      </Pill>}
    >
      {sourceReliabilityData ? (
        <div className="stack">
          <div className="metric-grid compact-metrics">
            <Metric label="Excellent" value={sourceReliabilityData.summary.excellent_count} caption="85+ score" icon={ShieldCheck} />
            <Metric label="Stable" value={sourceReliabilityData.summary.stable_count} caption="70+ score" icon={Activity} />
            <Metric label="Watch" value={sourceReliabilityData.summary.watch_count} caption="needs review" icon={Bell} />
            <Metric label="Broken" value={sourceReliabilityData.summary.broken_count} caption="fix first" icon={CircleDot} />
          </div>
          <div className="tag-row">
            {sourceReliabilityData.summary.recommendations.slice(0, 4).map((item) => (
              <Pill tone="gold" key={item}>{item}</Pill>
            ))}
          </div>
          <div className="source-list">
            {sourceReliabilityData.sources.slice(0, 12).map((source) => (
              <article className="source-card" key={`reliability-${source.source_name}`}>
                <div className="source-main">
                  <div>
                    <div className="card-meta">
                      <Pill tone={source.status === "excellent" || source.status === "stable" ? "green" : source.status === "watch" ? "gold" : "coral"}>
                        {source.status}
                      </Pill>
                      <Pill>{source.source_type}</Pill>
                      <Pill>{source.political_leaning}</Pill>
                      {source.configured_reliability !== null && source.configured_reliability !== undefined ? (
                        <Pill>{Math.round(source.configured_reliability * 100)}% configured</Pill>
                      ) : null}
                    </div>
                    {source.source_url ? (
                      <a href={source.source_url} target="_blank" rel="noreferrer">{source.source_name}</a>
                    ) : (
                      <strong>{source.source_name}</strong>
                    )}
                    <p>
                      {source.new_total} new / {source.duplicate_total} dupes / {source.error_total} errors across {source.attempts} recent runs.
                      {" "}Latest: {source.latest_status.replaceAll("_", " ")} at {dateLabel(source.latest_checked_at)}
                    </p>
                    <div className="tag-row">
                      <Pill>{Math.round(source.duplicate_rate * 100)}% duplicate</Pill>
                      <Pill tone={source.error_rate ? "coral" : "green"}>{Math.round(source.error_rate * 100)}% error</Pill>
                      <Pill>{source.healthy_runs} healthy runs</Pill>
                      {source.stopped_early_runs ? <Pill tone="gold">{source.stopped_early_runs} caught up</Pill> : null}
                    </div>
                    {source.recommendations.slice(0, 2).map((item) => (
                      <p className="muted" key={`${source.source_name}-${item}`}>{item}</p>
                    ))}
                    {source.latest_error_sample ? <p className="limit-warning">{source.latest_error_sample}</p> : null}
                  </div>
                  <div className="trend-score">{source.score}</div>
                </div>
              </article>
            ))}
          </div>
        </div>
      ) : (
        <div className="empty-state">Reliability scorecard loads after ingestion history exists.</div>
      )}
    </Panel>
  );
}

export function WarRoomSchedulerStatus({ schedulerStatusData }: { schedulerStatusData?: SchedulerStatus }) {
  return (
    <Panel
      eyebrow="Automation"
      title="Scheduler Status"
      action={<Pill tone={schedulerStatusData?.stale_warning ? "coral" : "green"}>{schedulerStatusData?.status || "unknown"}</Pill>}
    >
      {schedulerStatusData ? (
        <div className="stack">
          <div className="tag-row">
            <Pill>{schedulerStatusData.interval_minutes} min interval</Pill>
            <Pill tone={schedulerStatusData.inferred_running ? "green" : "coral"}>
              {schedulerStatusData.inferred_running ? "inferred running" : "attention needed"}
            </Pill>
            <Pill tone={schedulerStatusData.heartbeat?.healthy ? "green" : "gold"}>
              heartbeat {schedulerStatusData.heartbeat?.age_minutes ?? "none"} min
            </Pill>
            {schedulerStatusData.stale_minutes !== null && schedulerStatusData.stale_minutes !== undefined ? (
              <Pill>{schedulerStatusData.stale_minutes} min old</Pill>
            ) : null}
          </div>
          <p className="muted">Last run: {dateLabel(schedulerStatusData.last_run_at)}. Next expected: {dateLabel(schedulerStatusData.next_expected_run_at)}.</p>
          {schedulerStatusData.heartbeat?.payload?.status ? (
            <p className="muted">Heartbeat: {String(schedulerStatusData.heartbeat.payload.status)}.</p>
          ) : null}
          <p className="muted">{schedulerStatusData.start_command}</p>
        </div>
      ) : (
        <div className="empty-state">Scheduler status loads for admin users.</div>
      )}
    </Panel>
  );
}

export function WarRoomMorningBrief({
  dailyBriefData,
  articleTotal,
}: {
  dailyBriefData?: DailyBrief;
  articleTotal?: number;
}) {
  return (
    <Panel eyebrow="Daily Digest" title="Morning Brief Preview" className="span-2">
      {dailyBriefData ? (
        <div className="stack">
          <div className="card-meta">
            <Pill tone={dailyBriefData.risk.level === "high" || dailyBriefData.risk.level === "critical" ? "coral" : "gold"}>
              Risk {dailyBriefData.risk.score}/100
            </Pill>
            <Pill>{dailyBriefData.period_days} day window</Pill>
            <Pill>{dateLabel(dailyBriefData.generated_at)}</Pill>
          </div>
          <h3>{dailyBriefData.headline}</h3>
          <div className="brief-grid">
            <article className="brief-item">
              <Newspaper size={20} />
              <strong>{dailyBriefData.top_articles.length} lead articles</strong>
              <p>{dailyBriefData.top_articles[0]?.title || "No top article available."}</p>
            </article>
            <article className="brief-item">
              <CircleDot size={20} />
              <strong>{dailyBriefData.validated_stories.length} validated stories</strong>
              <p>{dailyBriefData.validated_stories[0]?.summary || "No cross-source story in this brief window."}</p>
            </article>
            <article className="brief-item">
              <UsersRound size={20} />
              <strong>{dailyBriefData.trending_entities[0]?.name || "No top entity"}</strong>
              <p>{dailyBriefData.recommended_actions[0] || "Continue monitoring."}</p>
            </article>
          </div>
          <div className="tag-row">
            {dailyBriefData.recommended_actions.slice(0, 5).map((action) => (
              <Pill tone="gold" key={action}>{action}</Pill>
            ))}
          </div>
        </div>
      ) : (
        <div className="empty-state">Daily brief is loading from stored news and story clusters.</div>
      )}
    </Panel>
  );
}

export function WarRoomTopStories({ storyClusterData }: { storyClusterData: StoryCluster[] }) {
  return (
    <Panel eyebrow="Evidence" title="Top Cross-Source Stories" className="span-2">
      <div className="stack">
        {storyClusterData.slice(0, 4).map((cluster) => (
          <article className="trend-card" key={cluster.id}>
            <div>
              <div className="card-meta">
                <Pill tone={cluster.status === "validated" ? "green" : "gold"}>{cluster.status.replaceAll("_", " ")}</Pill>
                <Pill>{cluster.source_count} sources</Pill>
                <Pill>{cluster.article_count} articles</Pill>
              </div>
              <h3>{cluster.title}</h3>
              <p>{cluster.summary}</p>
            </div>
            <div className="trend-score">{cluster.source_count}</div>
          </article>
        ))}
      </div>
    </Panel>
  );
}
