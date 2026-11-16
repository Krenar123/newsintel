/** The three panels that run and protect the pipeline.
 *
 *  Backups, live ops and scheduler control sit together because they are
 *  one job: keeping ingestion running, and being able to go back if it
 *  goes wrong. The actions they call live in opsActions.ts, shared with
 *  the war room, which offers the same buttons in a smaller form.
 *
 *  Each panel keeps its own status line. Before this split there was one
 *  shared `backupStatusText` and one shared `schedulerActionStatus`, so
 *  backing up from the war room wrote its result into a panel on a page
 *  nobody was looking at.
 *
 *  The data arrives as props rather than being fetched here: the
 *  overview and war room read the same three queries, so they belong to
 *  the page.
 */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Activity, Bell, CircleDot, ShieldCheck } from "lucide-react";

import type { BackupStatus, LiveOpsStatus, SchedulerStatus } from "./api";
import {
  createDatabaseBackup,
  runSchedulerAction,
  showRestorePlan,
  verifyBackup,
} from "./opsActions";
import { Metric, Panel, Pill, Recommendations, dateLabel } from "./ui";

export function AdminBackups({ backupData }: { backupData?: BackupStatus }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState("");

  const createBackup = () => createDatabaseBackup(queryClient, setStatus);
  const restorePlan = (filename: string) => showRestorePlan(filename, setStatus);
  const runDrill = (filename: string) => verifyBackup(filename, setStatus);

  return (
          <Panel eyebrow="Backups" title="Database Backup / Restore">
            <div className="stack">
              <div className="tag-row">
                <button className="primary-button" type="button" onClick={() => createBackup()}>
                  Create Backup
                </button>
                {/* The newest file is not the same as the newest file
                    that would restore. */}
                {backupData?.latest_restorable
                  ? <Pill tone="green">Latest usable {dateLabel(backupData.latest_restorable.created_at)}</Pill>
                  : backupData?.latest
                    ? <Pill tone="coral">Newest backup does not restore</Pill>
                    : <Pill tone="gold">No backup</Pill>}
              </div>
              <p className="muted">{backupData?.restore_note || "Backup status is loading."}</p>
              <div className="source-list">
                {backupData?.backups.slice(0, 5).map((backup) => (
                  <article className="source-card" key={backup.filename}>
                    <div className="source-main">
                      <div>
                        <div className="card-meta">
                          <Pill tone={backup.verified_status === "ok" ? "green"
                            : backup.verified_status === "empty" ? "gold" : "coral"}>
                            {(backup.verified_status || "unchecked").replaceAll("_", " ")}
                          </Pill>
                        </div>
                        <strong>{backup.filename}</strong>
                        <p>{Math.round(backup.size_bytes / 1024)} KB / {dateLabel(backup.created_at)}</p>
                        {backup.restorable ? <p className="muted">{backup.restorable}</p> : null}
                      </div>
                      <div className="stack">
                        <button className="text-button" type="button" onClick={() => runDrill(backup.filename)}>
                          Verify
                        </button>
                        <button className="text-button" type="button" onClick={() => restorePlan(backup.filename)}>
                          Restore Steps
                        </button>
                      </div>
                    </div>
                  </article>
                )) || <div className="empty-state">No backups created yet.</div>}
              </div>
              {status ? <p className="muted">{status}</p> : null}
            </div>
          </Panel>
  );
}

export function AdminLiveOps({
  liveOpsData,
  onSourceDrilldown,
}: {
  liveOpsData?: LiveOpsStatus;
  onSourceDrilldown: (sourceName: string) => void;
}) {
  return (
          <Panel
            eyebrow="Live Ops"
            title="Continuous Ingestion"
            action={
              <Pill tone={liveOpsData?.overall === "healthy" ? "green" : liveOpsData?.overall === "watch" ? "gold" : "coral"}>
                {liveOpsData?.overall?.replaceAll("_", " ") || "loading"}
              </Pill>
            }
          >
            {liveOpsData ? (
              <div className="stack">
                <div className="metric-grid compact-metrics">
                  <Metric label="Cadence" value={`${liveOpsData.target_interval_minutes}m`} caption="target interval" icon={Activity} />
                  <Metric label="Freshness" value={liveOpsData.scheduler.stale_minutes ?? "-"} caption="minutes since run" icon={CircleDot} />
                  <Metric label="Dup Stop" value={liveOpsData.ingestion.caught_up_sources} caption={`threshold ${liveOpsData.duplicate_stop_threshold}`} icon={ShieldCheck} />
                  <Metric label="Attention" value={liveOpsData.ingestion.attention_sources} caption="sources" icon={Bell} accent />
                </div>
                <div className="tag-row">
                  <Pill tone={liveOpsData.scheduler.process_running ? "green" : "gold"}>
                    {liveOpsData.scheduler.process_running ? "scheduler running" : "process stopped"}
                  </Pill>
                  <Pill tone={liveOpsData.scheduler.heartbeat_healthy ? "green" : "gold"}>
                    heartbeat {liveOpsData.scheduler.heartbeat_age_minutes ?? "none"} min
                  </Pill>
                  <Pill>{liveOpsData.ingestion.new_total} new</Pill>
                  <Pill>{liveOpsData.ingestion.duplicate_total} duplicates</Pill>
                  <Pill>{Math.round(liveOpsData.ingestion.duplicate_rate * 100)}% duplicate rate</Pill>
                  <Pill>{liveOpsData.ingestion.rss_only_sources} RSS only</Pill>
                </div>
                <div className="drawer-section">
                  <Recommendations items={liveOpsData.recommendations} label="Operator notes" />
                </div>
                {liveOpsData.attention_sources.length ? (
                  <div className="drawer-section">
                    <p className="eyebrow">Needs Attention</p>
                    <div className="tag-row">
                      {liveOpsData.attention_sources.slice(0, 6).map((source) => (
                        <button className="text-button" key={source.id} type="button" onClick={() => onSourceDrilldown(source.source_name)}>
                          {source.source_name}
                        </button>
                      ))}
                    </div>
                  </div>
                ) : null}
              </div>
            ) : (
              <div className="empty-state">Live operations status is loading.</div>
            )}
          </Panel>
  );
}

export function AdminSchedulerControl({
  schedulerStatusData,
}: {
  schedulerStatusData?: SchedulerStatus;
}) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState("");

  const schedulerAction = (action: "start" | "stop" | "run_once") =>
    runSchedulerAction(queryClient, setStatus, action);

  return (
          <Panel
            eyebrow="Automation"
            title="Scheduler Control"
            action={<Pill tone={schedulerStatusData?.stale_warning ? "coral" : "green"}>{schedulerStatusData?.status || "unknown"}</Pill>}
          >
            {schedulerStatusData ? (
              <div className="stack">
                <div className="metric-grid compact-metrics">
                  <Metric label="Interval" value={`${schedulerStatusData.interval_minutes}m`} caption="target cadence" icon={Activity} />
                  <Metric label="Last Run" value={schedulerStatusData.stale_minutes ?? "-"} caption="minutes ago" icon={CircleDot} />
                  <Metric label="Next" value={dateLabel(schedulerStatusData.next_expected_run_at)} caption="expected run" icon={Bell} />
                  <Metric
                    label="Mode"
                    value={schedulerStatusData.process?.running ? "On" : schedulerStatusData.inferred_running ? "Fresh" : "Check"}
                    caption={schedulerStatusData.process?.pid ? `pid ${schedulerStatusData.process.pid}` : "process"}
                    icon={ShieldCheck}
                    accent
                  />
                </div>
                <div className="tag-row">
                  <button className="primary-button inline-action" type="button" onClick={() => schedulerAction("start")}>
                    Start Scheduler
                  </button>
                  <button className="text-button" type="button" onClick={() => schedulerAction("run_once")}>
                    Run One Cycle
                  </button>
                  <button className="text-button" type="button" onClick={() => schedulerAction("stop")}>
                    Stop Scheduler
                  </button>
                  <Pill tone={schedulerStatusData.process?.running ? "green" : "gold"}>
                    {schedulerStatusData.process?.running ? "process running" : "process stopped"}
                  </Pill>
                  <Pill tone={schedulerStatusData.heartbeat?.healthy ? "green" : "gold"}>
                    heartbeat {schedulerStatusData.heartbeat?.age_minutes ?? "none"} min
                  </Pill>
                </div>
                {status ? <p className="muted">{status}</p> : null}
                <div className="drawer-section">
                  <p className="eyebrow">Start Command</p>
                  <p className="code-line">{schedulerStatusData.start_command}</p>
                  <p className="muted">{schedulerStatusData.stop_hint}</p>
                  {schedulerStatusData.process?.pid_file ? (
                    <p className="code-line">{schedulerStatusData.process.pid_file}</p>
                  ) : null}
                  {schedulerStatusData.heartbeat?.payload?.status ? (
                    <p className="muted">Heartbeat status: {String(schedulerStatusData.heartbeat.payload.status)}</p>
                  ) : null}
                </div>
                <div className="drawer-section">
                  <p className="eyebrow">Logs</p>
                  <p className="code-line">{schedulerStatusData.logs.stdout}</p>
                  <p className="code-line">{schedulerStatusData.logs.stderr}</p>
                </div>
              </div>
            ) : (
              <div className="empty-state">Scheduler status is unavailable.</div>
            )}
          </Panel>
  );
}
