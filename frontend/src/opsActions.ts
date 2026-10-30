/** Running the pipeline by hand: ingest, process, scheduler, backup.
 *
 *  These are offered from four places -- the war room's operational
 *  health panel, the source health panel, the admin live-ops panel and
 *  the admin ingestion panel -- which is what kept them in App. As with
 *  the entity actions, the shared thing is the request and the caches it
 *  invalidates, not the status line, so each caller passes a `report` and
 *  shows its own.
 *
 *  They report progressively rather than returning one string at the end.
 *  A full ingestion run is three sequential calls and takes minutes; an
 *  operator watching a dead button for that long will click it again.
 *
 *  The invalidation lists are named sets. They were hand-written per
 *  action before, and had drifted: processing the queue extracts entities
 *  and rewrites article text, but refreshed neither the article quality
 *  report, the entity quality report nor the launch checklist that counts
 *  them. Those three panels sat on stale numbers until something else
 *  happened to refetch them.
 */
import type { QueryClient } from "@tanstack/react-query";

import { api } from "./api";
import type { IngestionRunProgress, ScraperPreflight } from "./api";

/** The corpus itself, and the reads derived straight from it. */
const CONTENT_KEYS = ["articles", "entities", "trends", "political-risk"];

/** Cross-source story grouping, which only a rebuild changes. */
const STORY_KEYS = ["story-clusters", "story-spread"];

/** The operator scoreboards. Every one of them counts something about
 *  the corpus, so anything that changes the corpus moves all of them. */
const QUALITY_KEYS = [
  "article-quality",
  "entity-quality-report",
  "intelligence-qa",
  "ops-fix-queue",
  "launch-checklist",
];

/** How the pipeline itself is doing, as opposed to what it produced. */
const PIPELINE_KEYS = [
  "scheduler-status",
  "live-ops",
  "source-health",
  "source-reliability",
  "ingestion-runs",
  "client-brief-readiness",
];

export type Report = (text: string) => void;

function refresh(queryClient: QueryClient, ...sets: string[][]) {
  for (const key of sets.flat()) {
    queryClient.invalidateQueries({ queryKey: [key] });
  }
}

function message(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

export async function processQueueNow(queryClient: QueryClient, report: Report) {
  report("Processing saved article queue...");
  try {
    const result = await api.processQueue();
    report(`Processed ${result.processed} articles with ${result.errors} errors.`);
    // Processing does not regroup stories, so STORY_KEYS stays out.
    refresh(queryClient, CONTENT_KEYS, QUALITY_KEYS, PIPELINE_KEYS);
  } catch (error) {
    report(message(error, "Processing failed"));
  }
}

export async function runIngestionNow(queryClient: QueryClient, report: Report) {
  report("Running scraper/RSS ingestion now. This can take a few minutes...");
  try {
    const ingest = await api.ingestNow();
    report(`Ingestion saved ${ingest.new} new articles, skipped ${ingest.duplicate} duplicates. Processing queue...`);
    const processed = await api.processQueue();
    report(
      `Ingestion complete: ${ingest.new} new / ${ingest.duplicate} duplicates. Processed ${processed.processed} articles. Rebuilding clusters...`
    );
    await api.rebuildStoryClusters();
    report(`Done: ${ingest.new} new articles, ${ingest.duplicate} duplicates, ${processed.processed} processed.`);
    refresh(queryClient, CONTENT_KEYS, STORY_KEYS, QUALITY_KEYS, PIPELINE_KEYS);
  } catch (error) {
    report(message(error, "Ingestion failed"));
  }
}

/** How often to ask what became of a started run, and when to stop
 *  asking. A full cycle is minutes, not seconds, so polling faster buys
 *  nothing; the ceiling is there because a process that was never going
 *  to finish must not leave the line saying "running" forever. */
const RUN_POLL_SECONDS = 5;
const RUN_WAIT_CEILING_SECONDS = 15 * 60;

const sleep = (seconds: number) =>
  new Promise((resolve) => setTimeout(resolve, seconds * 1000));

function elapsed(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  return minutes ? `${minutes}m ${seconds % 60}s` : `${seconds}s`;
}

function count(n: number, noun: string): string {
  return `${n} ${noun}${n === 1 ? "" : "s"}`;
}

function describe(run: NonNullable<IngestionRunProgress["run"]>): string {
  const took = elapsed(run.elapsed_seconds);
  if (run.status === "failed") {
    return `Run #${run.id} failed after ${took}${run.notes ? `: ${run.notes}` : "."}`;
  }
  const errors = run.total_error ? `, ${count(run.total_error, "error")}` : "";
  return `Run #${run.id} finished in ${took}: ${count(run.total_new, "new article")}, ${count(run.total_duplicate, "duplicate")}${errors}.`;
}

/** Follow a run the dashboard started, until it ends or we give up.
 *
 *  Nothing did this before. The click reported "started" and then went
 *  quiet: no finish, no failure, no counts, and no refresh of the pages
 *  the run had just changed. An operator's only option was to reload and
 *  guess whether anything had happened.
 */
export async function followIngestionRun(
  queryClient: QueryClient,
  report: Report,
  since: string,
) {
  for (let waited = 0; waited < RUN_WAIT_CEILING_SECONDS; waited += RUN_POLL_SECONDS) {
    await sleep(RUN_POLL_SECONDS);
    let progress: IngestionRunProgress;
    try {
      progress = await api.ingestionRunSince(since);
    } catch (error) {
      report(message(error, "Lost track of the run; check the scheduler logs."));
      return;
    }
    if (progress.state === "pending") {
      report("Scheduler started. Waiting for the run to begin...");
      continue;
    }
    const run = progress.run!;
    if (progress.state === "running") {
      // The scheduler writes its totals when the run ends, so there is
      // no partial count to show; the elapsed time is the honest signal
      // that something is still happening.
      report(`Run #${run.id} in progress, ${elapsed(run.elapsed_seconds)} so far...`);
      continue;
    }
    report(describe(run));
    // Now the corpus really has changed, which is the moment the start
    // of this action could not refresh for.
    refresh(queryClient, CONTENT_KEYS, STORY_KEYS, QUALITY_KEYS, PIPELINE_KEYS);
    return;
  }
  report("Still running after 15 minutes. Check the scheduler logs for progress.");
}

export async function runSchedulerAction(
  queryClient: QueryClient,
  report: Report,
  action: "start" | "stop" | "run_once",
) {
  report(`${action.replace("_", " ")} requested...`);
  try {
    if (action === "run_once") {
      const started = await api.runSchedulerOnce();
      report(`Scheduler ${String(started.status || action)}.`);
      // The spawned process returns before it has done anything, so the
      // corpus is unchanged here; only the pipeline's own state differs.
      // The content refresh happens when the run actually ends.
      refresh(queryClient, PIPELINE_KEYS, QUALITY_KEYS);
      if (started.requested_at) {
        await followIngestionRun(queryClient, report, started.requested_at);
      }
      return;
    }
    const result = action === "start" ? await api.startScheduler() : await api.stopScheduler();
    report(`Scheduler ${String(result.status || action)}.`);
    refresh(queryClient, PIPELINE_KEYS, QUALITY_KEYS);
  } catch (error) {
    report(message(error, "Scheduler action failed"));
  }
}

export async function createDatabaseBackup(queryClient: QueryClient, report: Report) {
  report("Creating backup...");
  try {
    const result = await api.createBackup();
    report(`Backup created: ${result.filename}`);
    // Three panels ask "is there a recent backup" as a readiness check.
    refresh(queryClient, ["backups", "launch-checklist", "intelligence-qa", "ops-fix-queue"]);
  } catch (error) {
    report(message(error, "Backup failed"));
  }
}

/** The restore drill: open the file and ask SQLite whether it is
 *  intact. A backup nobody has opened is a guess. */
export async function verifyBackup(filename: string, report: Report) {
  report(`Checking ${filename}...`);
  try {
    const result = await api.verifyBackup(filename);
    report(result.restorable);
  } catch (error) {
    report(message(error, "Could not verify the backup"));
  }
}

export async function showRestorePlan(filename: string, report: Report) {
  report("Preparing restore steps...");
  try {
    const result = await api.restorePlan(filename);
    report(result.steps.join(" | "));
  } catch (error) {
    report(message(error, "Could not prepare restore plan"));
  }
}

/** Returns the source to open in the drilldown drawer, which belongs to
 *  the page rather than to any one panel. */
export async function runPilotPreflight(
  queryClient: QueryClient,
  report: Report,
): Promise<ScraperPreflight | undefined> {
  report("Running pilot preflight on top sources...");
  try {
    const result = await api.scraperPreflight();
    const failing = result.sources.filter((source) => ["failing", "no_links", "error"].includes(source.status));
    report(
      `Preflight complete: ${result.summary.healthy || 0} healthy, ${result.summary.degraded || 0} degraded, ${failing.length} failing.`
    );
    refresh(queryClient, ["source-health", "source-reliability"]);
    return result.sources[0];
  } catch (error) {
    report(message(error, "Pilot preflight failed"));
    return undefined;
  }
}
