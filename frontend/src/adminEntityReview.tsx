/** Entity review: deciding which extracted names a client may ever see.
 *
 *  Extraction is generous on purpose, so this queue is where a person says
 *  which of its guesses are real. Nothing reaches a client-facing pack
 *  until it is approved here, which makes this the quality gate for every
 *  name the product prints.
 *
 *  The actions live in entityActions.ts as plain functions, because three
 *  other panels approve entities too. This component keeps the status line
 *  they write into; the others ignore it and let the row disappear.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, CircleDot, ShieldCheck, UsersRound } from "lucide-react";

import { api } from "./api";
import type { Entity, EntityLexiconCoverage, EntityQualityReport } from "./api";
import {
  addEntityToLexicon,
  bulkHideNoiseEntities,
  mergeEntity,
  mergeLexiconAliases,
  reviewEntity,
} from "./entityActions";
import { Metric, Panel, Pill, Recommendations } from "./ui";

export function AdminEntityReview({
  entityQualityData,
  // The merge-into list is the dashboard's entity search, shared with the
  // entities page, so it arrives rather than being fetched again here.
  entityData,
}: {
  entityQualityData?: EntityQualityReport;
  entityData: Entity[];
}) {
  const queryClient = useQueryClient();
  const [entityReviewStatus, setEntityReviewStatus] = useState("");
  const [entityLexiconStatus, setEntityLexiconStatus] = useState("");
  const [mergeTargets, setMergeTargets] = useState<Record<number, string>>({});

  const entityReviewQueue = useQuery({
    queryKey: ["entity-review"],
    queryFn: () => api.entityReviewQueue(),
  });
  const entityLexiconCoverage = useQuery<EntityLexiconCoverage>({
    queryKey: ["entity-lexicon-coverage"],
    queryFn: () => api.entityLexiconCoverage(),
  });
  const entityReviewData = entityReviewQueue.data ?? [];
  const entityLexiconData = entityLexiconCoverage.data;

  async function review(entityId: number, status: string, entityType?: string) {
    setEntityReviewStatus("Saving entity review...");
    setEntityReviewStatus(await reviewEntity(queryClient, entityId, status, entityType));
  }

  async function merge(entityId: number) {
    const targetEntityId = Number(mergeTargets[entityId]);
    if (!targetEntityId) {
      setEntityReviewStatus("Choose a target entity first.");
      return;
    }
    setEntityReviewStatus("Merging entity...");
    const result = await mergeEntity(queryClient, entityId, targetEntityId);
    if (result === "Merged") setMergeTargets({ ...mergeTargets, [entityId]: "" });
    setEntityReviewStatus(result);
  }

  async function bulkHide() {
    setEntityReviewStatus("Checking entity quality...");
    setEntityReviewStatus(await bulkHideNoiseEntities(queryClient));
  }

  async function mergeAliases() {
    setEntityReviewStatus("Merging curated lexicon aliases...");
    setEntityReviewStatus(await mergeLexiconAliases(queryClient));
  }

  async function addToLexicon(entityId: number) {
    setEntityLexiconStatus("Adding entity to curated lexicon...");
    setEntityLexiconStatus(await addEntityToLexicon(queryClient, entityId));
  }

  return (
    <>
              <Panel
                eyebrow="Data Quality"
                title="Entity Review"
                action={
                  <div className="tag-row">
                    <Pill tone={entityReviewData.length ? "gold" : "green"}>{entityReviewData.length} queued</Pill>
                    <button className="text-button" type="button" onClick={bulkHide}>
                      Auto-hide Noise
                    </button>
                    <button className="text-button" type="button" onClick={mergeAliases}>
                      Merge Lexicon Aliases
                    </button>
                  </div>
                }
              >
                {entityQualityData ? (
                  <div className="stack">
                    <div className="metric-grid compact-metrics">
                      <Metric label="Checked" value={entityQualityData.checked} caption="unapproved entities" icon={UsersRound} />
                      <Metric label="Suspicious" value={entityQualityData.suspicious_count} caption="validator flags" icon={Bell} />
                    </div>
                    <div className="tag-row">
                      {Object.entries(entityQualityData.reason_counts).slice(0, 8).map(([reason, count]) => (
                        <Pill tone="gold" key={reason}>{reason.replaceAll("_", " ")}: {count}</Pill>
                      ))}
                    </div>
                    {entityQualityData.examples.length ? (
                      <div className="draft-list">
                        {entityQualityData.examples.slice(0, 6).map((entity) => (
                          <article className="draft-card" key={`quality-${entity.id}`}>
                            <div className="card-meta">
                              <Pill>{entity.entity_type}</Pill>
                              <Pill tone="gold">{entity.total_mentions} mentions</Pill>
                              {entity.reasons.slice(0, 3).map((reason) => (
                                <Pill tone="coral" key={`${entity.id}-${reason}`}>{reason.replaceAll("_", " ")}</Pill>
                              ))}
                            </div>
                            <strong>{entity.name}</strong>
                          </article>
                        ))}
                      </div>
                    ) : null}
                  </div>
                ) : null}
                <div className="source-list">
                  {entityReviewData.length ? (
                    entityReviewData.map((entity) => (
                      <article className="source-card" key={entity.id}>
                        <div className="source-main">
                          <div>
                            <div className="card-meta">
                              <Pill tone={entity.status === "hidden" ? "coral" : entity.status === "approved" ? "green" : "gold"}>
                                {entity.status.replaceAll("_", " ")}
                              </Pill>
                              <Pill>{entity.entity_type}</Pill>
                              <Pill tone="gold">{entity.total_mentions} mentions</Pill>
                              <Pill>{entity.trust_tier?.replaceAll("_", " ") || "legacy"}</Pill>
                              {entity.confidence != null ? <Pill>{Math.round(entity.confidence * 100)}% candidate score</Pill> : null}
                            </div>
                            <strong>{entity.name}</strong>
                            <p>{entity.canonical_name}</p>
                            {entity.provenance?.length ? <p className="muted">Found by {entity.provenance.join(", ")}.</p> : null}
                            {entity.decision_reasons?.length ? (
                              <p className="muted">{entity.decision_reasons.map((reason) => reason.replaceAll("_", " ")).join(" · ")}</p>
                            ) : null}
                            {entity.review_notes ? <p className="muted">{entity.review_notes}</p> : null}
                            <div className="filter-row">
                              <select
                                value={mergeTargets[entity.id] || ""}
                                onChange={(event) => setMergeTargets({ ...mergeTargets, [entity.id]: event.target.value })}
                              >
                                <option value="">Merge target</option>
                                {entityData
                                  .filter((target) => target.id !== entity.id)
                                  .slice(0, 120)
                                  .map((target) => (
                                    <option value={target.id} key={target.id}>
                                      {target.name} · {target.entity_type} · {target.total_mentions}
                                    </option>
                                  ))}
                              </select>
                              <button className="text-button" type="button" onClick={() => merge(entity.id)}>
                                Merge
                              </button>
                            </div>
                          </div>
                          <div className="stack">
                            <button className="text-button" type="button" onClick={() => review(entity.id, "approved")}>
                              Approve
                            </button>
                            <button className="text-button" type="button" onClick={() => review(entity.id, "hidden")}>
                              Hide
                            </button>
                            <button className="text-button" type="button" onClick={() => review(entity.id, "needs_review")}>
                              Needs Review
                            </button>
                            <select
                              value={entity.entity_type}
                              onChange={(event) => review(entity.id, "approved", event.target.value)}
                            >
                              <option value="person">Person</option>
                              <option value="organization">Organization</option>
                              <option value="location">Location</option>
                            </select>
                          </div>
                        </div>
                      </article>
                    ))
                  ) : (
                    <div className="empty-state">No suspicious entities in the current review queue.</div>
                  )}
                </div>
                {entityReviewStatus ? <p className="muted">{entityReviewStatus}</p> : null}
              </Panel>

              <Panel
                eyebrow="Entity Accuracy"
                title="Lexicon Coverage"
                action={<Pill tone={(entityLexiconData?.missing_count ?? 0) || (entityLexiconData?.uncovered_count ?? 0) ? "gold" : "green"}>
                  {entityLexiconData?.matched_count ?? 0} matched
                </Pill>}
              >
                {entityLexiconData ? (
                  <div className="stack">
                    <div className="metric-grid compact-metrics">
                      <Metric label="Known" value={entityLexiconData.known_count} caption="curated YAML" icon={UsersRound} />
                      <Metric label="Matched" value={entityLexiconData.matched_count} caption="found in DB" icon={ShieldCheck} />
                      <Metric label="Missing" value={entityLexiconData.missing_count} caption="curated not found" icon={Bell} />
                      <Metric label="Uncovered" value={entityLexiconData.uncovered_count} caption="DB not curated" icon={CircleDot} />
                    </div>
                    <Recommendations items={entityLexiconData.recommendations} />
                    <div className="drawer-section">
                      <p className="eyebrow">High-Mention Entities Not In Lexicon</p>
                      <div className="source-list">
                        {entityLexiconData.uncovered_entities.length ? entityLexiconData.uncovered_entities.slice(0, 8).map((entity) => (
                          <article className="source-card" key={`uncovered-${entity.entity_id}`}>
                            <div className="source-main">
                              <div>
                                <div className="card-meta">
                                  <Pill>{entity.entity_type}</Pill>
                                  <Pill tone="gold">{entity.total_mentions} mentions</Pill>
                                  <Pill>{entity.status}</Pill>
                                </div>
                                <strong>{entity.name}</strong>
                                <p>{entity.suggested_action}</p>
                              </div>
                              <div className="button-row">
                                <button className="text-button" type="button" onClick={() => addToLexicon(entity.entity_id)}>
                                  Add to Lexicon
                                </button>
                                <button className="text-button" type="button" onClick={() => review(entity.entity_id, "approved")}>
                                  Approve
                                </button>
                              </div>
                            </div>
                          </article>
                        )) : <div className="empty-state">No high-mention uncovered entities in the current sample.</div>}
                      </div>
                    </div>
                    <div className="drawer-section">
                      <p className="eyebrow">Curated Entities Missing From DB</p>
                      <div className="tag-row">
                        {entityLexiconData.missing_examples.slice(0, 16).map((entity) => (
                          <Pill key={`missing-${entity.name}`}>{entity.name}</Pill>
                        ))}
                      </div>
                    </div>
                    <div className="drawer-section">
                      <p className="eyebrow">Lexicon file</p>
                      <p className="code-line">{entityLexiconData.lexicon_path}</p>
                    </div>
                    {entityLexiconStatus ? <p className="muted">{entityLexiconStatus}</p> : null}
                  </div>
                ) : (
                  <div className="empty-state">Lexicon coverage is loading.</div>
                )}
              </Panel>

    </>
  );
}
