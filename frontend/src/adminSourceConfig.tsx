/** Which sources the platform ingests, and whether their config is sound.
 *
 *  A source's settings feed almost every operational number downstream,
 *  so the validation panel sits above the editor: see what is wrong with
 *  the configuration before changing it.
 *
 *  The edit and sync actions are plain functions in sourceActions.ts,
 *  because the ingestion health panel and the source drilldown drawer
 *  edit sources too. The drilldown itself opens a drawer owned by the
 *  page, and the preflight status is shown in the war room as well, so
 *  both arrive as props.
 */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Bell, CircleDot, Gauge, ShieldCheck } from "lucide-react";

import type { SourceConfigValidation, SourceStat, SourceUpdateInput } from "./api";
import { syncSourcesFromConfig, updateSourceConfig } from "./sourceActions";
import { Metric, Panel, Pill } from "./ui";

export function AdminSourceConfig({
  sourceData,
  sourceConfigValidationData,
  scraperPreflightStatus,
  onSourceDrilldown,
  onRunSourcePreflight,
}: {
  sourceData: SourceStat[];
  sourceConfigValidationData?: SourceConfigValidation;
  scraperPreflightStatus: string;
  onSourceDrilldown: (sourceName: string) => void;
  onRunSourcePreflight: (sourceId: number) => void;
}) {
  const queryClient = useQueryClient();
  const [sourceConfigStatus, setSourceConfigStatus] = useState("");

  async function updateSource(sourceId: number, input: SourceUpdateInput) {
    setSourceConfigStatus("Updating source...");
    setSourceConfigStatus(await updateSourceConfig(queryClient, sourceId, input));
  }

  async function syncFromConfig() {
    setSourceConfigStatus("Syncing YAML sources to database...");
    setSourceConfigStatus(await syncSourcesFromConfig(queryClient));
  }

  return (
    <>
              <Panel
                eyebrow="Source Config"
                title="Config Validation"
                className="span-2"
                action={<Pill tone={(sourceConfigValidationData?.summary.critical_count ?? 0) ? "coral" : (sourceConfigValidationData?.summary.warning_count ?? 0) ? "gold" : "green"}>
                  {sourceConfigValidationData?.summary.issue_count ?? 0} issues
                </Pill>}
              >
                {sourceConfigValidationData ? (
                  <div className="stack">
                    <div className="metric-grid compact-metrics">
                      <Metric label="Healthy" value={sourceConfigValidationData.summary.healthy_count} caption="ready configs" icon={ShieldCheck} />
                      <Metric label="Warnings" value={sourceConfigValidationData.summary.warning_count} caption="polish needed" icon={Bell} />
                      <Metric label="Critical" value={sourceConfigValidationData.summary.critical_count} caption="must fix" icon={CircleDot} />
                      <Metric label="Disabled" value={sourceConfigValidationData.summary.disabled_count} caption="not active" icon={Gauge} />
                    </div>
                    <div className="tag-row">
                      {sourceConfigValidationData.recommendations.map((item) => (
                        <Pill tone={(sourceConfigValidationData.summary.critical_count || sourceConfigValidationData.summary.warning_count) ? "gold" : "green"} key={item}>
                          {item}
                        </Pill>
                      ))}
                      <button className="text-button" type="button" onClick={syncFromConfig}>
                        Sync YAML to DB
                      </button>
                    </div>
                    <div className="source-list compact-source">
                      {sourceConfigValidationData.sources
                        .filter((source) => source.status !== "healthy")
                        .slice(0, 8)
                        .map((source) => {
                          const firstIssue = source.issues[0];
                          return (
                            <article className="source-card" key={`config-validation-${source.source_name}`}>
                              <div className="source-main">
                                <div>
                                  <div className="card-meta">
                                    <Pill tone={source.status === "critical" ? "coral" : source.status === "warning" ? "gold" : "muted"}>
                                      {source.status}
                                    </Pill>
                                    <Pill>{source.rss_feed_count} RSS</Pill>
                                    <Pill>{source.listing_url_count} listings</Pill>
                                    <Pill>{source.selector_count} selectors</Pill>
                                  </div>
                                  <strong>{source.source_name || "Unnamed source"}</strong>
                                  <p>{firstIssue ? `${firstIssue.field}: ${firstIssue.message}` : "Source is disabled."}</p>
                                  {firstIssue ? <p>{firstIssue.suggested_fix}</p> : null}
                                </div>
                                {source.db_source_id ? (
                                  <button className="text-button" type="button" onClick={() => onRunSourcePreflight(source.db_source_id!)}>
                                    Preflight
                                  </button>
                                ) : null}
                              </div>
                            </article>
                          );
                        })}
                      {sourceConfigValidationData.sources.every((source) => source.status === "healthy") ? (
                        <div className="empty-state">All active source configs look ready for preflight.</div>
                      ) : null}
                    </div>
                    {sourceConfigValidationData.db_only_sources.length ? (
                      <p className="muted">DB-only sources: {sourceConfigValidationData.db_only_sources.join(", ")}</p>
                    ) : null}
                    <p className="muted">{sourceConfigValidationData.config_path}</p>
                  </div>
                ) : (
                  <div className="empty-state">Source config validation is loading.</div>
                )}
              </Panel>

              <Panel
                eyebrow="Source Config"
                title="Media Source Editor"
                className="span-2"
                action={<Pill tone="gold">{sourceData.length} sources</Pill>}
              >
                <div className="source-config-grid">
                  {sourceData.map((source) => (
                    <article className="source-card source-config-card" key={source.source_id}>
                      <div className="source-main">
                        <div>
                          <div className="card-meta">
                            <Pill tone={source.is_active ? "green" : "coral"}>{source.is_active ? "active" : "disabled"}</Pill>
                            <Pill>{source.source_type}</Pill>
                            <Pill>{source.political_leaning}</Pill>
                            <Pill tone="gold">{Math.round(source.reliability_score * 100)}%</Pill>
                          </div>
                          <strong>{source.name}</strong>
                          <p>{source.ownership || source.url}</p>
                        </div>
                        <button className="text-button" type="button" onClick={() => onSourceDrilldown(source.name)}>
                          Drilldown
                        </button>
                        <button className="text-button" type="button" onClick={() => onRunSourcePreflight(source.source_id)}>
                          Preflight
                        </button>
                      </div>
                      <div className="source-config-controls">
                        <label className="checkbox-row">
                          <input
                            type="checkbox"
                            checked={source.is_active}
                            onChange={(event) => updateSource(source.source_id, { is_active: event.target.checked })}
                          />
                          Active
                        </label>
                        <label className="checkbox-row">
                          <input
                            type="checkbox"
                            checked={Boolean(source.scraper_enabled)}
                            onChange={(event) => updateSource(source.source_id, { scraper_enabled: event.target.checked })}
                          />
                          Scraper
                        </label>
                        <label className="checkbox-row">
                          <input
                            type="checkbox"
                            checked={Boolean(source.rss_enabled)}
                            onChange={(event) => updateSource(source.source_id, { rss_enabled: event.target.checked })}
                          />
                          RSS
                        </label>
                        <label>
                          Reliability
                          <input
                            type="number"
                            min="0"
                            max="1"
                            step="0.05"
                            defaultValue={source.reliability_score}
                            onBlur={(event) => updateSource(source.source_id, { reliability_score: Number(event.target.value) })}
                          />
                        </label>
                        <label>
                          Type
                          <select
                            defaultValue={source.source_type}
                            onChange={(event) => updateSource(source.source_id, { source_type: event.target.value })}
                          >
                            <option value="news">News</option>
                            <option value="wire">Wire</option>
                            <option value="government">Government</option>
                            <option value="social_media">Social media</option>
                            <option value="blog">Blog</option>
                            <option value="investigative">Investigative</option>
                          </select>
                        </label>
                        <label>
                          Leaning
                          <select
                            defaultValue={source.political_leaning}
                            onChange={(event) => updateSource(source.source_id, { political_leaning: event.target.value })}
                          >
                            <option value="unknown">Unknown</option>
                            <option value="left">Left</option>
                            <option value="center">Center</option>
                            <option value="right">Right</option>
                            <option value="government">Government</option>
                            <option value="opposition">Opposition</option>
                          </select>
                        </label>
                        <label>
                          Min words
                          <input
                            type="number"
                            min="0"
                            max="500"
                            step="5"
                            defaultValue={source.min_word_count ?? 40}
                            onBlur={(event) => updateSource(source.source_id, { min_word_count: Number(event.target.value) })}
                          />
                        </label>
                        <label className="wide-control">
                          Ownership / notes
                          <input
                            defaultValue={source.ownership || ""}
                            onBlur={(event) => updateSource(source.source_id, { ownership: event.target.value })}
                            placeholder="owner, editorial note, relationship"
                          />
                        </label>
                        <label className="wide-control">
                          Scraper note
                          <input
                            defaultValue={source.yaml_note || ""}
                            onBlur={(event) => updateSource(source.source_id, { note: event.target.value })}
                            placeholder="why scraper/RSS is enabled, blocked, or needs review"
                          />
                        </label>
                      </div>
                    </article>
                  ))}
                </div>
                {sourceConfigStatus ? <p className="muted">{sourceConfigStatus}</p> : null}
                {scraperPreflightStatus ? <p className="muted">{scraperPreflightStatus}</p> : null}
              </Panel>
    </>
  );
}
