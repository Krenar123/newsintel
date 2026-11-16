/** The admin page's operational read-outs, plus the two queues that act
 *  on them.
 *
 *  These were the last large blocks inline in App. All but two are pure
 *  displays of data the page already holds -- the overview and war room
 *  read the same queries -- so the data arrives as props and nothing is
 *  fetched here.
 *
 *  The article audit's actions live in qualityActions.ts, because the
 *  cleanup panel and the war room offer the same decisions. Excluding an
 *  article removes it from every downstream output, so all three callers
 *  have to invalidate the same set.
 */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Bell, Brain, CircleDot, FileText, Gauge, Globe2, Newspaper, Search, ShieldCheck, UsersRound } from "lucide-react";

import type {
  ArticleQualityAudit,
  ClientBriefReadiness,
  EntityQualityReport,
  IngestionRun,
  IngestionSourceHealth,
  LaunchChecklist,
  OpsFixQueue,
  SearchQuality,
} from "./api";
import { reviewEntity } from "./entityActions";
import { bulkExcludeQualityArticles, reviewArticleQuality } from "./qualityActions";
import { Metric, Panel, Pill, Recommendations, dateLabel } from "./ui";

export function AdminLaunchChecklist({ launchChecklistData }: { launchChecklistData?: LaunchChecklist }) {
  return (
    <Panel
      eyebrow="Pilot Launch"
      title="Readiness Checklist"
      className="span-2"
      action={<Pill tone={launchChecklistData?.overall === "ready" ? "green" : "gold"}>{launchChecklistData?.overall?.replaceAll("_", " ") || "checking"}</Pill>}
    >
      <div className="brief-grid">
        {launchChecklistData?.checks.map((check) => (
          <article className="brief-item" key={check.key}>
            <Pill tone={check.status === "pass" ? "green" : check.status === "manual" ? "gold" : "coral"}>
              {check.status}
            </Pill>
            <strong>{check.label}</strong>
            <p>{check.detail}</p>
          </article>
        )) || <div className="empty-state">Loading launch checklist...</div>}
      </div>
    </Panel>
  );
}

export function AdminFixQueue({
  opsFixQueueData,
  onSourceDrilldown,
  onEntityHide,
}: {
  opsFixQueueData?: OpsFixQueue;
  onSourceDrilldown: (sourceName: string) => void;
  onEntityHide: (entityId: number) => void;
}) {
  return (
    <Panel
      eyebrow="Daily Ops"
      title="Fix Queue"
      className="span-2"
      action={<Pill tone={(opsFixQueueData?.summary.p0 ?? 0) ? "coral" : (opsFixQueueData?.summary.p1 ?? 0) ? "gold" : "green"}>
        {opsFixQueueData?.summary.total ?? 0} items
      </Pill>}
    >
      {opsFixQueueData ? (
        <div className="stack">
          <div className="metric-grid compact-metrics">
            <Metric label="P0" value={opsFixQueueData.summary.p0} caption="blocking" icon={Bell} />
            <Metric label="P1" value={opsFixQueueData.summary.p1} caption="important" icon={CircleDot} />
            <Metric label="P2" value={opsFixQueueData.summary.p2} caption="cleanup" icon={ShieldCheck} />
            <Metric label="Areas" value={Object.keys(opsFixQueueData.summary.by_area).length} caption="affected" icon={Gauge} />
          </div>
          <div className="source-list">
            {opsFixQueueData.items.slice(0, 10).map((item, index) => (
              <article className="source-card" key={`fix-${item.area}-${item.article_id || item.entity_id || item.source_id || item.source_stat_id || index}`}>
                <div className="source-main">
                  <div>
                    <div className="card-meta">
                      <Pill tone={item.priority === "p0" ? "coral" : item.priority === "p1" ? "gold" : "default"}>
                        {item.priority.toUpperCase()}
                      </Pill>
                      <Pill>{item.area.replaceAll("_", " ")}</Pill>
                    </div>
                    <strong>{item.title}</strong>
                    <p>{item.detail}</p>
                    <p className="muted">{item.suggested_action}</p>
                  </div>
                  {item.area === "source_health" && item.source_name ? (
                    <button className="text-button" type="button" onClick={() => onSourceDrilldown(item.source_name!)}>
                      Drilldown
                    </button>
                  ) : null}
                  {item.area === "entity_quality" && item.entity_id ? (
                    <button className="text-button" type="button" onClick={() => onEntityHide(item.entity_id!)}>
                      Hide
                    </button>
                  ) : null}
                </div>
              </article>
            ))}
            {!opsFixQueueData.items.length ? <div className="empty-state">No operational fixes queued right now.</div> : null}
          </div>
        </div>
      ) : (
        <div className="empty-state">Fix queue is loading.</div>
      )}
    </Panel>
  );
}

/** Counts here are of the *current* article and entity searches, which
 *  is why they are passed in rather than queried: the panel is a way to
 *  sanity-check bilingual matching against whatever the operator last
 *  searched for on the other pages. */
export function AdminSearchIndexNotes({
  articleTotal,
  entityCount,
  onTestSearch,
}: {
  articleTotal?: number;
  entityCount: number;
  onTestSearch: (term: string) => void;
}) {
  return (
    <Panel eyebrow="Search Index" title="Search Index Notes">
      <div className="stack">
        <p>
          Search now matches Macedonian Cyrillic and Latin input, so a user can type either "makedonija" or "Македонија" and reach the same stored coverage.
        </p>
        <div className="brief-grid">
          <article className="brief-item">
            <Search size={20} />
            <strong>Bilingual matching</strong>
            <p>Articles, entities, and keyword alerts use normalized search text.</p>
          </article>
          <article className="brief-item">
            <Newspaper size={20} />
            <strong>{articleTotal ?? "-"} articles visible</strong>
            <p>Current article search result count with active filters.</p>
          </article>
          <article className="brief-item">
            <UsersRound size={20} />
            <strong>{entityCount} entities visible</strong>
            <p>Current entity directory result count with active search.</p>
          </article>
        </div>
        <div className="tag-row">
          {["makedonija", "Македонија", "skopje", "Скопје", "vmro", "dui"].map((example) => (
            <button className="text-button" type="button" key={example} onClick={() => onTestSearch(example)}>
              Test {example}
            </button>
          ))}
        </div>
        <p className="muted">
          Existing local data was backfilled with normalized search text; future scraped articles are indexed during ingestion.
        </p>
      </div>
    </Panel>
  );
}

export function AdminSearchQuality({
  searchQualityData,
  onTestSearch,
}: {
  searchQualityData?: SearchQuality;
  onTestSearch: (term: string) => void;
}) {
  return (
    <Panel
      eyebrow="Search Index"
      title="Cyrillic / Latin Search Readiness"
      action={<Pill tone={searchQualityData?.status === "ready" ? "green" : searchQualityData ? "gold" : undefined}>
        {searchQualityData?.status?.replaceAll("_", " ") || "loading"}
      </Pill>}
    >
      {searchQualityData ? (
        <div className="stack">
          <div className="metric-grid compact-metrics">
            <Metric label="Articles" value={searchQualityData.article_count} caption="indexed scope" icon={Newspaper} />
            <Metric label="Entities" value={searchQualityData.entity_count} caption="visible scope" icon={UsersRound} />
            <Metric label="Article Gaps" value={searchQualityData.missing_article_search_text} caption="missing search text" icon={Search} accent />
            <Metric label="Entity Gaps" value={searchQualityData.missing_entity_search_text} caption="missing search text" icon={Brain} accent />
          </div>
          {/* A stale row looks indexed, so it never showed up in the gap
              counts above; it just quietly failed to match. */}
          {searchQualityData.stale_article_search_text + searchQualityData.stale_entity_search_text ? (
            <div className="limit-warning">
              <strong>
                {`${searchQualityData.stale_article_search_text + searchQualityData.stale_entity_search_text} of `}
                {`${searchQualityData.sampled_articles + searchQualityData.sampled_entities} sampled rows `}
                {"were indexed by an older normalizer."}
              </strong>
              <p>
                {"They look indexed but will not match searches that now work. "}
                {"Run the backfill below."}
              </p>
              {searchQualityData.stale_examples.length ? (
                <p className="muted">{`For example: ${searchQualityData.stale_examples.slice(0, 3).join("; ")}`}</p>
              ) : null}
            </div>
          ) : null}
          <div className="draft-list">
            {searchQualityData.query_checks.map((check) => (
              <article className="draft-card" key={check.label}>
                <div className="card-meta">
                  <Pill tone={check.status === "pass" ? "green" : "gold"}>{check.status}</Pill>
                  <Pill>{check.article_total} articles</Pill>
                  <Pill>{check.entity_total} entities</Pill>
                </div>
                <strong>{check.query}</strong>
                <p>{check.variants.slice(0, 3).join(" / ")}</p>
                <button className="text-button" type="button" onClick={() => onTestSearch(check.query)}>
                  Test in dashboard
                </button>
              </article>
            ))}
          </div>
          <div className="drawer-section">
            <Recommendations items={searchQualityData.recommendations} label="Operator notes" />
            <p className="eyebrow">Backfill command</p>
            <p className="code-line">{searchQualityData.backfill_command}</p>
          </div>
        </div>
      ) : (
        <div className="empty-state">Search quality is loading.</div>
      )}
    </Panel>
  );
}

export function AdminIngestionTimeline({ ingestionRunData }: { ingestionRunData: IngestionRun[] }) {
  return (
    <Panel eyebrow="Automation" title="Ingestion Run Timeline">
      <div className="source-list">
        {ingestionRunData.length ? ingestionRunData.map((run) => (
          <article className="source-card" key={run.id}>
            <div className="source-main">
              <div>
                <div className="card-meta">
                  <Pill tone={run.status === "completed" ? "green" : run.status === "failed" ? "coral" : "gold"}>{run.status}</Pill>
                  <Pill>{run.run_type}</Pill>
                  <Pill>{dateLabel(run.finished_at || run.started_at)}</Pill>
                </div>
                <strong>Run #{run.id}</strong>
                <p>{run.notes || "No notes."}</p>
              </div>
              <div className="stack">
                <Pill tone="green">{run.total_new} new</Pill>
                <Pill>{run.total_duplicate + run.total_duplicate_fuzzy} dupes</Pill>
                <Pill tone={run.total_error ? "coral" : "green"}>{run.total_error} errors</Pill>
              </div>
            </div>
          </article>
        )) : (
          <div className="empty-state">No ingestion runs recorded yet.</div>
        )}
      </div>
    </Panel>
  );
}

export function AdminBriefReadiness({
  clientBriefReadinessData,
}: {
  clientBriefReadinessData: ClientBriefReadiness[];
}) {
  return (
    <Panel eyebrow="Clients" title="Daily Brief Readiness">
      <div className="source-list">
        {clientBriefReadinessData.length ? clientBriefReadinessData.map((item) => (
          <article className="source-card" key={item.client_id}>
            <div className="source-main">
              <div>
                <div className="card-meta">
                  <Pill tone={item.ready ? "green" : "gold"}>{item.status}</Pill>
                  <Pill>{item.client_type}</Pill>
                  <Pill>{item.plan}</Pill>
                </div>
                <strong>{item.client_name}</strong>
                <p>{item.recommendation}</p>
              </div>
              <div className="stack">
                <Pill>{item.matched_articles} matches</Pill>
                <Pill>{item.source_count} sources</Pill>
                <Pill tone={item.high_risk_items ? "coral" : "green"}>{item.high_risk_items} high risk</Pill>
              </div>
            </div>
          </article>
        )) : (
          <div className="empty-state">No client readiness data yet.</div>
        )}
      </div>
    </Panel>
  );
}

export function AdminArticleAudit({ articleQualityData }: { articleQualityData?: ArticleQualityAudit }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState("");

  async function review(articleId: number, next: "approved" | "needs_review" | "excluded") {
    setStatus("Saving article quality review...");
    setStatus(await reviewArticleQuality(queryClient, articleId, next));
  }

  async function bulkExclude() {
    setStatus("Excluding currently flagged article-quality issues...");
    setStatus(await bulkExcludeQualityArticles(queryClient));
  }

  return (
    <Panel
      eyebrow="Quality"
      title="Stored Article Audit"
      action={
        <div className="tag-row">
          <Pill tone={articleQualityData?.issue_count ? "gold" : "green"}>
            {articleQualityData?.issue_count ?? 0}{articleQualityData?.issue_count_capped ? "+" : ""} flagged
          </Pill>
          <button className="text-button" type="button" onClick={() => bulkExclude()}>
            Exclude Flagged
          </button>
        </div>
      }
    >
      {articleQualityData ? (
        <div className="stack">
          <div className="tag-row">
            {Object.entries(articleQualityData.reason_counts).map(([reason, count]) => (
              <Pill tone="gold" key={reason}>
                {reason.replaceAll("_", " ")} {count}
              </Pill>
            ))}
          </div>
          {articleQualityData.issues.length ? (
            <div className="source-list">
              {articleQualityData.issues.map((issue) => (
                <article className="source-card" key={issue.article_id}>
                  <div className="source-main">
                    <div>
                      <div className="card-meta">
                        <Pill>{issue.source_name}</Pill>
                        <Pill>{issue.ingestion_method}</Pill>
                        <Pill tone={issue.quality_status === "excluded" ? "coral" : issue.quality_status === "approved" ? "green" : "gold"}>
                          {issue.quality_status.replaceAll("_", " ")}
                        </Pill>
                        {issue.word_count ? <Pill>{issue.word_count} words</Pill> : null}
                        {issue.reasons.map((reason) => (
                          <Pill tone="gold" key={reason}>{reason.replaceAll("_", " ")}</Pill>
                        ))}
                      </div>
                      <a href={issue.url} target="_blank" rel="noreferrer">{issue.title}</a>
                      <p>{dateLabel(issue.published_at || issue.ingested_at)}</p>
                      {issue.quality_notes ? <p className="muted">{issue.quality_notes}</p> : null}
                    </div>
                    <div className="stack">
                      <strong>#{issue.article_id}</strong>
                      <button className="text-button" type="button" onClick={() => review(issue.article_id, "approved")}>
                        Approve
                      </button>
                      <button className="text-button" type="button" onClick={() => review(issue.article_id, "needs_review")}>
                        Review
                      </button>
                      <button className="text-button" type="button" onClick={() => review(issue.article_id, "excluded")}>
                        Exclude
                      </button>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <div className="empty-state">No suspicious stored articles found in the latest audit window.</div>
          )}
          {articleQualityData.cleanup_command ? (
            <div className="drawer-section">
              <p className="eyebrow">Dry-run cleanup</p>
              <p className="code-line">{articleQualityData.cleanup_command}</p>
            </div>
          ) : null}
          {status ? <p className="muted">{status}</p> : null}
        </div>
      ) : (
        <div className="empty-state">Article quality audit is loading.</div>
      )}
    </Panel>
  );
}

/** What each kind of queue item is, in the operator's words.
 *
 *  The order is the order the tiles appear in; an area with nothing
 *  waiting gets no tile, so the row is always a breakdown of the
 *  badge beside the title rather than a fixed set of mostly-zeroes. */
const FIX_QUEUE_AREAS: { area: string; icon: typeof Globe2; caption: string }[] = [
  { area: "source_health", icon: Globe2, caption: "sources needing attention after the latest run" },
  { area: "article_quality", icon: FileText, caption: "article quality items to approve or exclude" },
  { area: "entity_quality", icon: UsersRound, caption: "suspicious entities to hide, merge, or approve" },
  { area: "source_config", icon: Gauge, caption: "source configs with issues to correct" },
  { area: "attack_review", icon: ShieldCheck, caption: "flagged attack claims to confirm or dismiss" },
];

export function PostIngestionCleanupPanel({
  opsFixQueue,
  onSourceDrilldown,
}: {
  opsFixQueue?: OpsFixQueue;
  onSourceDrilldown: (sourceName: string) => void;
}) {
  const queryClient = useQueryClient();
  // Approve, Exclude and Hide each return a sentence saying what they
  // did, and every button here threw it away. Excluding an article
  // takes it out of the clusters, the risk scoring and the client
  // packs; the operator's only sign that any of it happened was the
  // row disappearing, which looks the same as a list refreshing.
  const [status, setStatus] = useState("");
  const total = opsFixQueue?.summary.total ?? 0;
  // Every number on this panel now comes off the queue the panel is
  // showing. The three tiles used to be fetched separately, and one of
  // those queries asked only about scraped articles while the queue
  // counts every ingestion method: an operator saw "0 article quality
  // items to approve or exclude" sitting directly above twenty-five of
  // them, each with its own Approve and Exclude button. The two other
  // tiles covered three of the queue's five kinds of work, so thirty-six
  // of sixty-one items were in no tile at all.
  const byArea = opsFixQueue?.summary.by_area ?? {};
  const areas = FIX_QUEUE_AREAS.filter(({ area }) => (byArea[area] ?? 0) > 0);
  const tone = total ? "gold" : "green";
  return (
    <Panel
      eyebrow="Post-Ingestion Cleanup"
      title="Operator Queue"
      className="span-2"
      action={<Pill tone={tone}>{total}{opsFixQueue?.summary.total_capped ? "+" : ""} queued</Pill>}
    >
      <div className="stack">
        {areas.length ? (
          <div className="brief-grid">
            {areas.map(({ area, icon: Icon, caption }) => (
              <article className="brief-item" key={area}>
                <Icon size={20} />
                <strong>{byArea[area]}</strong>
                <p>{caption}</p>
              </article>
            ))}
          </div>
        ) : null}
        {/* There was a second "Bulk Exclude Flagged Articles" here. It
            swept `method=scrape&limit=12` -- the scope the Stored
            Article Audit's own badge is counted over -- while this
            panel's queue counts every ingestion method, so the button
            sat under a tile reading 25 and excluded a different set,
            often none of them. It also threw away what it was told:
            the audit panel reports "Excluded N flagged articles", this
            copy discarded the result and the list simply got shorter.
            One bulk sweep, in the panel whose badge shares its scope.
            A prioritised queue is for deciding item by item, and every
            row below still has its own Approve and Exclude. */}
        <div className="source-list">
          {opsFixQueue?.items.length ? opsFixQueue.items.slice(0, 10).map((item, index) => (
            <article className="source-card" key={`cleanup-${item.area}-${item.article_id || item.entity_id || item.source_stat_id || index}`}>
              <div className="source-main">
                <div>
                  <div className="card-meta">
                    <Pill tone={item.priority === "p0" ? "coral" : item.priority === "p1" ? "gold" : "default"}>
                      {item.priority.toUpperCase()}
                    </Pill>
                    <Pill>{item.area.replaceAll("_", " ")}</Pill>
                  </div>
                  <strong>{item.title}</strong>
                  <p>{item.detail}</p>
                  <p className="muted">{item.suggested_action}</p>
                  {item.url ? <a className="article-title" href={item.url} target="_blank" rel="noreferrer">Open source URL</a> : null}
                </div>
                <div className="board-actions">
                  {item.area === "source_health" && item.source_name ? (
                    <button className="text-button" type="button" onClick={() => onSourceDrilldown(item.source_name!)}>
                      Drilldown
                    </button>
                  ) : null}
                  {item.area === "article_quality" && item.article_id ? (
                    <>
                      <button
                        className="text-button"
                        type="button"
                        onClick={async () => setStatus(await reviewArticleQuality(queryClient, item.article_id!, "approved"))}
                      >
                        Approve
                      </button>
                      <button
                        className="text-button"
                        type="button"
                        onClick={async () => setStatus(await reviewArticleQuality(queryClient, item.article_id!, "excluded"))}
                      >
                        Exclude
                      </button>
                    </>
                  ) : null}
                  {item.area === "entity_quality" && item.entity_id ? (
                    <button
                      className="text-button"
                      type="button"
                      onClick={async () => setStatus(await reviewEntity(queryClient, item.entity_id!, "hidden"))}
                    >
                      Hide
                    </button>
                  ) : null}
                </div>
              </div>
            </article>
          )) : (
            <div className="empty-state">No cleanup work after the latest ingestion run.</div>
          )}
        </div>
        {status ? <p className="muted" role="status">{status}</p> : null}
      </div>
    </Panel>
  );
}
