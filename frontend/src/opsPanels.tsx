/** The war room's three panels that do something, rather than report it.
 *
 *  They share their actions with the admin page and the client
 *  workspace, so the actions live in opsActions.ts and
 *  clientRiskActions.ts and each panel keeps the status line it shows.
 *  Daily Operations Command keeps three, because it offers three
 *  unrelated operations side by side and merging their output into one
 *  line would make the last click overwrite the previous answer.
 *
 *  Two things stay callbacks from the page: opening a response pack and
 *  opening the preflight report both put something in a page-level
 *  drawer, which is not this panel's to own.
 */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Activity, Bell, CircleDot, FileText, Globe2, ShieldCheck } from "lucide-react";

import type {
  Alert,
  BackupStatus,
  ClientBriefReadiness,
  ClientDashboard,
  ArticleQualityAudit,
  IngestionSourceHealth,
  LiveOpsStatus,
  LaunchChecklist,
  ScraperPreflight,
  SchedulerStatus,
} from "./api";
import { createWatchlistAlert, saveRiskItemAsIncident } from "./clientRiskActions";
import {
  createDatabaseBackup,
  runIngestionNow,
  runPilotPreflight,
  runSchedulerAction,
} from "./opsActions";
import { Metric, Panel, Pill, dateLabel } from "./ui";

export function WarRoomOpsCommand({
  launchChecklistData,
  schedulerStatusData,
  sourceHealthData,
  backupData,
  clientBriefReadinessData,
  alertData,
  onPreflightResult,
  onOpenAdmin,
}: {
  launchChecklistData?: LaunchChecklist;
  schedulerStatusData?: SchedulerStatus;
  sourceHealthData?: IngestionSourceHealth;
  backupData?: BackupStatus;
  clientBriefReadinessData: ClientBriefReadiness[];
  alertData: Alert[];
  onPreflightResult: (preflight: ScraperPreflight) => void;
  onOpenAdmin: () => void;
}) {
  const queryClient = useQueryClient();
  const [schedulerStatus, setSchedulerStatus] = useState("");
  const [preflightStatus, setPreflightStatus] = useState("");
  const [backupStatus, setBackupStatus] = useState("");

  const scheduler = (action: "start" | "stop" | "run_once") =>
    runSchedulerAction(queryClient, setSchedulerStatus, action);
  const backup = () => createDatabaseBackup(queryClient, setBackupStatus);

  async function preflight() {
    const first = await runPilotPreflight(queryClient, setPreflightStatus);
    if (first) {
      onPreflightResult(first);
    }
  }

  return (
    <Panel
      eyebrow="Pilot Readiness"
      title="Daily Operations Command"
      className="span-2"
      action={<Pill tone={launchChecklistData?.overall === "ready" ? "green" : "gold"}>{launchChecklistData?.overall?.replaceAll("_", " ") || "checking"}</Pill>}
    >
      <div className="ops-command-grid">
        <article className="brief-item">
          <ShieldCheck size={20} />
          <strong>Scheduler</strong>
          <p>
            {schedulerStatusData
              ? `${schedulerStatusData.status}; last run ${schedulerStatusData.stale_minutes ?? "unknown"} min ago; heartbeat ${schedulerStatusData.heartbeat?.age_minutes ?? "none"} min.`
              : "Scheduler status is loading."}
          </p>
        </article>
        <article className="brief-item">
          <Globe2 size={20} />
          <strong>Sources</strong>
          <p>
            {sourceHealthData?.summary
              ? `${sourceHealthData.summary.healthy_count} healthy, ${sourceHealthData.summary.attention_count} need attention, ${sourceHealthData.summary.caught_up_count} caught up.`
              : "Source health is loading."}
          </p>
        </article>
        <article className="brief-item">
          <FileText size={20} />
          <strong>Backups</strong>
          <p>{backupData?.latest ? `Latest backup ${dateLabel(backupData.latest.created_at)}.` : "Create a backup before major ingestion or demos."}</p>
        </article>
        <article className="brief-item">
          <Bell size={20} />
          <strong>Client Ops</strong>
          <p>{clientBriefReadinessData.filter((item) => item.ready).length} clients ready for daily briefs; {alertData.filter((alert) => alert.is_active).length} alerts active.</p>
        </article>
      </div>
      <div className="tag-row ops-action-row">
        <button className="primary-button inline-action" type="button" onClick={() => scheduler("start")}>
          Start Scheduler
        </button>
        <button className="text-button" type="button" onClick={() => scheduler("run_once")}>
          Run One Cycle
        </button>
        <button className="text-button" type="button" onClick={() => preflight()}>
          Scraper Preflight
        </button>
        <button className="text-button" type="button" onClick={() => backup()}>
          Backup DB
        </button>
        <button className="text-button" type="button" onClick={onOpenAdmin}>
          Admin Detail
        </button>
      </div>
      {schedulerStatus ? <p className="muted">{schedulerStatus}</p> : null}
      {preflightStatus ? <p className="muted">{preflightStatus}</p> : null}
      {backupStatus ? <p className="muted">{backupStatus}</p> : null}
    </Panel>
  );
}

export function WarRoomSourceHealth({
  sourceHealthData,
  onSetUpDigest,
}: {
  sourceHealthData?: IngestionSourceHealth;
  onSetUpDigest: () => void;
}) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState("");

  const ingest = () => runIngestionNow(queryClient, setStatus);

  return (
    <Panel eyebrow="Source Trust" title="Operational Health">
      {sourceHealthData?.summary ? (
        <div className="stack">
          <div className="tag-row">
            <Pill tone="green">{sourceHealthData.summary.healthy_count} healthy</Pill>
            <Pill tone="gold">{sourceHealthData.summary.caught_up_count} caught up</Pill>
            <Pill tone={sourceHealthData.summary.attention_count ? "coral" : "green"}>
              {sourceHealthData.summary.attention_count} attention
            </Pill>
            {sourceHealthData.summary.latest_run_age_minutes !== null && sourceHealthData.summary.latest_run_age_minutes !== undefined ? (
              <Pill>{sourceHealthData.summary.latest_run_age_minutes} min old</Pill>
            ) : null}
          </div>
          {sourceHealthData.run ? (
            <div className="metric-grid compact-metrics">
              <Metric label="New" value={sourceHealthData.run.total_new} caption="last run" icon={Activity} />
              <Metric
                label="Dupes"
                value={sourceHealthData.run.total_duplicate + sourceHealthData.run.total_duplicate_fuzzy}
                caption="skipped"
                icon={CircleDot}
              />
            </div>
          ) : null}
          {sourceHealthData.summary.recommendations.slice(0, 3).map((item) => (
            <p className="muted" key={item}>{item}</p>
          ))}
          <p className="muted">Scheduler target: run ingestion every 10-15 minutes and stop each source once duplicate streaks show it is caught up.</p>
          <button className="text-button" type="button" onClick={() => ingest()}>
            Run Ingestion Now
          </button>
          <button className="text-button" type="button" onClick={onSetUpDigest}>
            Set Up Daily Digest
          </button>
          {status ? <p className="muted">{status}</p> : null}
        </div>
      ) : (
        <div className="empty-state">Source health loads for admin users.</div>
      )}
    </Panel>
  );
}

export function WarRoomWatchlistRisks({
  clientDash,
  activeClientId,
  userEmail,
  onOpenResponsePack,
}: {
  clientDash?: ClientDashboard;
  activeClientId?: number;
  userEmail: string;
  onOpenResponsePack: (watchlistItemId: number) => void;
}) {
  const queryClient = useQueryClient();
  const [caseStatus, setCaseStatus] = useState("");
  const [alertStatus, setAlertStatus] = useState("");

  async function saveCase(watchlistItemId: number) {
    if (!activeClientId) return;
    setCaseStatus("Preparing case file...");
    setCaseStatus(await saveRiskItemAsIncident(queryClient, activeClientId, watchlistItemId));
  }

  async function createAlert(watchlistItemId: number) {
    const item = clientDash?.watchlist.find((entry) => entry.id === watchlistItemId);
    if (!item) return;
    setAlertStatus("Creating watchlist alert...");
    setAlertStatus(await createWatchlistAlert(queryClient, item, userEmail));
  }

  return (
    <Panel eyebrow="Client Defense" title="Watchlist Risks">
      <div className="stack">
        {clientDash?.risk_items.length ? (
          clientDash.risk_items.slice(0, 5).map((item) => (
            <article className="risk-event" key={item.watchlist_item_id}>
              <div className="card-meta">
                <Pill tone={item.severity === "critical" || item.severity === "high" ? "coral" : "gold"}>
                  {item.severity}
                </Pill>
                <Pill>{item.source_count} sources</Pill>
                <Pill>{item.article_count} articles</Pill>
              </div>
              <strong>{item.label}</strong>
              <p>{item.recommended_action}</p>
              <div className="card-meta">
                <button className="text-button" type="button" onClick={() => onOpenResponsePack(item.watchlist_item_id)}>
                  Response Pack
                </button>
                <button className="text-button" type="button" onClick={() => saveCase(item.watchlist_item_id)}>
                  Save Case
                </button>
                <button className="text-button" type="button" onClick={() => createAlert(item.watchlist_item_id)}>
                  Create Alert
                </button>
              </div>
            </article>
          ))
        ) : (
          <div className="empty-state">No active client risk items in the selected period.</div>
        )}
        {caseStatus ? <p className="muted">{caseStatus}</p> : null}
        {alertStatus ? <p className="muted">{alertStatus}</p> : null}
      </div>
    </Panel>
  );
}

export function OperationsFreshnessPanel({
  scheduler,
  liveOps,
  sourceHealth,
  articleQuality,
  canRunScheduler,
}: {
  scheduler?: SchedulerStatus;
  liveOps?: LiveOpsStatus;
  sourceHealth?: IngestionSourceHealth;
  articleQuality?: ArticleQualityAudit;
  canRunScheduler: boolean;
}) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState("");

  const scheduler_ = (action: "start" | "stop" | "run_once") =>
    runSchedulerAction(queryClient, setStatus, action);
  const tone = liveOps?.overall === "healthy" ? "green" : liveOps?.overall === "watch" ? "gold" : scheduler?.stale_warning ? "coral" : "green";
  return (
    <Panel
      eyebrow="Live Operation"
      title="Freshness and Scraper Reliability"
      className="span-2"
      action={<Pill tone={tone}>{liveOps?.overall?.replaceAll("_", " ") || scheduler?.status || "checking"}</Pill>}
    >
      <div className="ops-command-grid">
        <article className="brief-item">
          <Activity size={20} />
          <strong>{scheduler?.interval_minutes ?? liveOps?.target_interval_minutes ?? "-"} min cadence</strong>
          <p>Last run {scheduler?.stale_minutes ?? liveOps?.scheduler.stale_minutes ?? "-"} minutes ago; next expected {dateLabel(scheduler?.next_expected_run_at || liveOps?.scheduler.next_expected_run_at)}.</p>
        </article>
        <article className="brief-item">
          <ShieldCheck size={20} />
          <strong>{liveOps?.ingestion.caught_up_sources ?? sourceHealth?.summary?.caught_up_count ?? 0} caught-up sources</strong>
          <p>Duplicate stopping prevents wasting time once portals are already current.</p>
        </article>
        <article className="brief-item">
          <Globe2 size={20} />
          <strong>{sourceHealth?.summary?.healthy_count ?? "-"} healthy sources</strong>
          <p>{sourceHealth?.summary?.attention_count ?? liveOps?.ingestion.attention_sources ?? 0} sources need attention.</p>
        </article>
        <article className="brief-item">
          <FileText size={20} />
          <strong>{articleQuality?.issue_count ?? 0} quality flags</strong>
          <p>Article quality should stay clean before demos and exports.</p>
        </article>
      </div>
      {liveOps?.last_run ? (
        <div className="ops-run-strip">
          <Pill tone={liveOps.last_run.status === "completed" ? "green" : liveOps.last_run.status === "failed" ? "coral" : "gold"}>
            run #{liveOps.last_run.id} {liveOps.last_run.status}
          </Pill>
          <Pill>{liveOps.last_run.total_raw} raw</Pill>
          <Pill tone="green">{liveOps.last_run.total_new} new</Pill>
          <Pill>{liveOps.last_run.total_duplicate + liveOps.last_run.total_duplicate_fuzzy} dupes</Pill>
          <Pill tone={liveOps.last_run.total_error ? "coral" : "green"}>{liveOps.last_run.total_error} errors</Pill>
          <Pill>finished {dateLabel(liveOps.last_run.finished_at || liveOps.last_run.started_at)}</Pill>
        </div>
      ) : null}
      <div className="tag-row ops-action-row">
        {canRunScheduler ? <button className="primary-button inline-action" type="button" onClick={() => scheduler_("start")}>Start Scheduler</button> : null}
        {canRunScheduler ? <button className="text-button" type="button" onClick={() => scheduler_("run_once")}>Run One Cycle</button> : null}
        {liveOps?.recommendations.slice(0, 4).map((item) => <Pill tone="gold" key={item}>{item}</Pill>)}
      </div>
      {/* The overview is where an operator most often starts the
          scheduler, and until now that click reported nothing: the
          status it wrote was only rendered on two other pages. */}
      {status ? <p className="muted" role="status">{status}</p> : null}
    </Panel>
  );
}
