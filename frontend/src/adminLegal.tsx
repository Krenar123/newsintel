/** The legal reference library, for an administrator.
 *
 *  Macedonian legal references are the one kind of content in this product
 *  that a lawyer has to sign off before a client may lean on it, so this
 *  screen is built around that: add a reference, see how much of the
 *  required coverage exists, assign it to named counsel, and record their
 *  decision as an audit entry that cannot be edited afterwards.
 *
 *  It owns its own state and its own queries. Both were gated on "the admin
 *  page is open", which is exactly when this component is mounted, so the
 *  gate is the mount now.
 */
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, BookOpenText, FileText, ShieldCheck } from "lucide-react";

import { api } from "./api";
import type {
  LegalDocumentInput,
  LegalQuality,
  LegalReviewAssignmentInput,
  LegalReviewInput,
} from "./api";
import { Metric, Panel, Pill, dateLabel } from "./ui";

const EMPTY_LEGAL_FORM: LegalDocumentInput = {
  title: "",
  country_code: "mk",
  legal_area: "",
  source_url: "",
  source_name: "",
  source_status: "needs_review",
  language: "mk",
  tags: [],
  summary: "",
  reference_text: "",
  article_refs: "",
  confidence_score: 0.4,
  notes: "",
};

/** Where a half-typed reference lives between page views.
 *
 *  Before this screen was its own component it sat inside App, so a draft
 *  survived a trip to another tab simply because nothing unmounted. It does
 *  not any more, and losing a half-written legal reference because you went
 *  to check an article is a bad trade for a tidier file. sessionStorage is
 *  per-tab and clears itself when the tab closes, and every access is
 *  guarded because a private window refuses it.
 */
const DRAFT_KEY = "newsintel.legal-reference-draft";

function readDraft(): { form: LegalDocumentInput; tags: string } | null {
  try {
    const raw = sessionStorage.getItem(DRAFT_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function writeDraft(form: LegalDocumentInput, tags: string) {
  try {
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ form, tags }));
  } catch {
    // Storage is a convenience here; the form still works without it.
  }
}

function clearDraft() {
  try {
    sessionStorage.removeItem(DRAFT_KEY);
  } catch {
    // Same.
  }
}

export function AdminLegalLibrary() {
  const queryClient = useQueryClient();
  const [legalSearch, setLegalSearch] = useState("");
  const [legalForm, setLegalForm] = useState<LegalDocumentInput>(
    () => readDraft()?.form ?? EMPTY_LEGAL_FORM,
  );
  const [legalTagsText, setLegalTagsText] = useState(() => readDraft()?.tags ?? "");
  const [legalSaveStatus, setLegalSaveStatus] = useState("");
  const [selectedLegalReviewId, setSelectedLegalReviewId] = useState<number | undefined>();
  const [legalReviewStatus, setLegalReviewStatus] = useState("");
  const [legalReviewForm, setLegalReviewForm] = useState<LegalReviewInput>({
    decision: "needs_review",
    reviewer_name: "",
    reviewer_organization: "",
    notes: "",
  });
  const [legalAssignmentForm, setLegalAssignmentForm] = useState<LegalReviewAssignmentInput>({
    reviewer_name: "",
    reviewer_email: "",
    reviewer_organization: "",
    reviewer_jurisdiction: "",
    qualification_reference: "",
    scope: "Verify the exact official text, amendments, cited article numbers, and limits for client-facing use.",
    due_at: "",
    notes: "",
  });
  const [legalAssignmentStatus, setLegalAssignmentStatus] = useState("");

  useEffect(() => writeDraft(legalForm, legalTagsText), [legalForm, legalTagsText]);

  // No enabled flag: these ran only while the admin page was open, and that
  // is now the same thing as this component being mounted.
  const legalDocuments = useQuery({
    queryKey: ["legal-documents", legalSearch],
    queryFn: () => api.legalDocuments(legalSearch),
  });
  const legalQuality = useQuery<LegalQuality>({
    queryKey: ["legal-quality"],
    queryFn: api.legalQuality,
  });

  const legalQualityData = legalQuality.data;
  const legalDocumentData = legalDocuments.data ?? [];
  const selectedLegalReview = legalDocumentData.find(
    (document) => document.id === selectedLegalReviewId
  );

  async function saveLegalDocument(event: React.FormEvent) {
    event.preventDefault();
    setLegalSaveStatus("Saving legal reference...");
    try {
      await api.createLegalDocument({
        ...legalForm,
        tags: legalTagsText
          .split(",")
          .map((tag) => tag.trim())
          .filter(Boolean),
      });
      setLegalSaveStatus("Saved");
      setLegalForm(EMPTY_LEGAL_FORM);
      setLegalTagsText("");
      clearDraft();
      queryClient.invalidateQueries({ queryKey: ["legal-documents"] });
      queryClient.invalidateQueries({ queryKey: ["legal-quality"] });
    } catch (error) {
      setLegalSaveStatus(error instanceof Error ? error.message : "Save failed");
    }
  }

  async function submitLegalReview(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedLegalReviewId) return;
    setLegalReviewStatus("Saving audited review...");
    try {
      const review = await api.reviewLegalDocument(selectedLegalReviewId, legalReviewForm);
      setLegalReviewStatus(`Saved: ${review.status_before.replaceAll("_", " ")} → ${review.status_after.replaceAll("_", " ")}`);
      setLegalReviewForm({
        ...legalReviewForm,
        decision: "needs_review",
        notes: "",
      });
      queryClient.invalidateQueries({ queryKey: ["legal-documents"] });
      queryClient.invalidateQueries({ queryKey: ["legal-quality"] });
    } catch (error) {
      setLegalReviewStatus(error instanceof Error ? error.message : "Review failed");
    }
  }

  async function assignLegalReview(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedLegalReviewId) return;
    setLegalAssignmentStatus("Assigning counsel review...");
    try {
      const assignment = await api.assignLegalReview(selectedLegalReviewId, {
        ...legalAssignmentForm,
        due_at: legalAssignmentForm.due_at
          ? `${legalAssignmentForm.due_at}T17:00:00`
          : undefined,
      });
      setLegalAssignmentStatus(`Assigned to ${assignment.reviewer_name}`);
      setLegalAssignmentForm({
        ...legalAssignmentForm,
        reviewer_name: "",
        reviewer_email: "",
        reviewer_organization: "",
        due_at: "",
        notes: "",
      });
    } catch (error) {
      setLegalAssignmentStatus(error instanceof Error ? error.message : "Assignment failed");
    }
  }

  return (
    <>
              <Panel
                eyebrow="Legal Library"
                title="Legal Readiness"
                action={<Pill tone={legalQualityData?.status === "ready" ? "green" : legalQualityData?.status === "needs_review" ? "gold" : "coral"}>
                  {legalQualityData?.status?.replaceAll("_", " ") || "loading"}
                </Pill>}
              >
                {legalQualityData ? (
                  <div className="stack">
                    <div className="metric-grid compact-metrics">
                      <Metric label="References" value={legalQualityData.total} caption="stored" icon={BookOpenText} />
                      <Metric label="Official+" value={legalQualityData.official_or_verified} caption="official or verified" icon={ShieldCheck} />
                      <Metric label="Lawyer" value={legalQualityData.lawyer_verified_count} caption="verified" icon={FileText} />
                      <Metric label="Review" value={legalQualityData.needs_review_count + legalQualityData.outdated_count} caption="needs attention" icon={Bell} accent />
                    </div>
                    <div className="tag-row">
                      {Object.entries(legalQualityData.status_counts).map(([status, count]) => (
                        <Pill key={status} tone={status === "official" || status === "lawyer_verified" ? "green" : count ? "gold" : undefined}>
                          {status.replaceAll("_", " ")}: {count}
                        </Pill>
                      ))}
                    </div>
                    <div className="drawer-section">
                      <p className="eyebrow">Coverage Areas</p>
                      <div className="tag-row">
                        {legalQualityData.areas.length ? legalQualityData.areas.map((item) => (
                          <Pill key={item.area}>{item.area}: {item.count}</Pill>
                        )) : <Pill tone="gold">No legal areas yet</Pill>}
                      </div>
                    </div>
                    {/* Which of the gaps below is actually costing
                        something. Counsel time is the scarce resource,
                        and coverage alone treats every absence as equally
                        urgent. */}
                    <div className="drawer-section">
                      <p className="eyebrow">Where Counsel Time Helps Most</p>
                      <p className="muted">{legalQualityData.counsel_priorities.headline}</p>
                      <div className="draft-list">
                        {legalQualityData.counsel_priorities.areas
                          .filter((item) => item.priority > 0)
                          .map((item) => (
                            <article className="draft-card" key={item.key}>
                              <div className="card-meta">
                                <Pill tone={item.state === "unbacked" ? "coral" : item.state === "assigned" ? "default" : "gold"}>
                                  {item.state === "unbacked" ? "nothing behind it"
                                    : item.state === "assigned" ? "with counsel"
                                    : "not signed off"}
                                </Pill>
                                <Pill>{`${item.demand} allegation(s) in ${legalQualityData.counsel_priorities.window_days}d`}</Pill>
                                {item.reference_count ? <Pill>{item.reference_count} refs</Pill> : null}
                              </div>
                              <strong>{item.label}</strong>
                              <p>{item.what_to_ask_counsel}</p>
                            </article>
                          ))}
                        {legalQualityData.counsel_priorities.areas.every((item) => item.priority === 0) ? (
                          <div className="empty-state">
                            Nothing to send counsel: every legal area in use has a signed-off reference.
                          </div>
                        ) : null}
                      </div>
                      <p className="muted">{legalQualityData.counsel_priorities.note}</p>
                    </div>
                    <div className="drawer-section">
                      <p className="eyebrow">Required Legal Coverage</p>
                      <div className="tag-row">
                        <Pill tone="green">covered: {legalQualityData.coverage_summary.covered}</Pill>
                        <Pill tone="gold">research: {legalQualityData.coverage_summary.research_lead}</Pill>
                        <Pill tone={legalQualityData.coverage_summary.missing ? "coral" : "green"}>
                          missing: {legalQualityData.coverage_summary.missing}
                        </Pill>
                      </div>
                      <div className="draft-list">
                        {legalQualityData.required_coverage.map((item) => (
                          <article className="draft-card" key={item.key}>
                            <div className="card-meta">
                              <Pill tone={item.status === "covered" ? "green" : item.status === "research_lead" ? "gold" : "coral"}>
                                {item.status.replaceAll("_", " ")}
                              </Pill>
                              <Pill>{item.official_or_verified} official+</Pill>
                              <Pill>{item.total_references} refs</Pill>
                            </div>
                            <strong>{item.label}</strong>
                            <p>
                              {item.top_references.length
                                ? item.top_references.map((ref) => ref.title).join(" | ")
                                : "Add an official source or reviewed research lead."}
                            </p>
                          </article>
                        ))}
                      </div>
                    </div>
                    <div className="drawer-section">
                      <p className="eyebrow">Review Notes</p>
                      {legalQualityData.recommendations.map((item) => (
                        <p className="muted" key={item}>{item}</p>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="empty-state">Legal readiness is loading.</div>
                )}
              </Panel>

              <Panel eyebrow="Legal Library" title="Add Macedonian Legal Reference">
                <form className="admin-form" onSubmit={saveLegalDocument}>
                  <div className="form-grid">
                    <label>
                      Law / document title
                      <input
                        value={legalForm.title}
                        onChange={(event) => setLegalForm({ ...legalForm, title: event.target.value })}
                        placeholder="Law on Civil Liability for Insult and Defamation"
                        required
                      />
                    </label>
                    <label>
                      Legal area
                      <input
                        value={legalForm.legal_area}
                        onChange={(event) => setLegalForm({ ...legalForm, legal_area: event.target.value })}
                        placeholder="defamation, elections, constitution"
                        required
                      />
                    </label>
                  </div>
                  <div className="form-grid">
                    <label>
                      Source URL
                      <input
                        value={legalForm.source_url}
                        onChange={(event) => setLegalForm({ ...legalForm, source_url: event.target.value })}
                        placeholder="PDF or source page"
                      />
                    </label>
                    <label>
                      Source status
                      <select
                        value={legalForm.source_status}
                        onChange={(event) => setLegalForm({ ...legalForm, source_status: event.target.value })}
                      >
                        <option value="needs_review">Needs review</option>
                        <option value="official">Official</option>
                        <option value="unofficial_copy">Unofficial copy</option>
                        <option value="outdated_possible">Outdated possible</option>
                      </select>
                    </label>
                  </div>
                  <label>
                    Summary / guidance
                    <textarea
                      value={legalForm.summary}
                      onChange={(event) => setLegalForm({ ...legalForm, summary: event.target.value })}
                      placeholder="What this law is useful for and how cautiously it should be used"
                    />
                  </label>
                  <label>
                    Reference text
                    <textarea
                      value={legalForm.reference_text}
                      onChange={(event) => setLegalForm({ ...legalForm, reference_text: event.target.value })}
                      placeholder="Paste relevant article text or extracted PDF section"
                    />
                  </label>
                  <div className="form-grid">
                    <label>
                      Article refs
                      <input
                        value={legalForm.article_refs}
                        onChange={(event) => setLegalForm({ ...legalForm, article_refs: event.target.value })}
                        placeholder="Article 16, Article 25..."
                      />
                    </label>
                    <label>
                      Tags
                      <input
                        value={legalTagsText}
                        onChange={(event) => setLegalTagsText(event.target.value)}
                        placeholder="speech, defamation, election"
                      />
                    </label>
                  </div>
                  <div className="form-grid">
                    <label>
                      Source name
                      <input
                        value={legalForm.source_name}
                        onChange={(event) => setLegalForm({ ...legalForm, source_name: event.target.value })}
                        placeholder="Official Gazette, ministry, court, PDF mirror"
                      />
                    </label>
                    <label>
                      Confidence
                      <input
                        type="number"
                        min="0"
                        max="1"
                        step="0.05"
                        value={legalForm.confidence_score}
                        onChange={(event) => setLegalForm({ ...legalForm, confidence_score: Number(event.target.value) })}
                      />
                    </label>
                  </div>
                  <button className="primary-button" type="submit">Save Legal Reference</button>
                  {legalSaveStatus ? <p className="muted">{legalSaveStatus}</p> : null}
                </form>
              </Panel>

              {selectedLegalReview ? (
                <Panel
                  eyebrow="Audited Legal Review"
                  title={selectedLegalReview.title}
                  action={<button className="text-button" type="button" onClick={() => setSelectedLegalReviewId(undefined)}>Close</button>}
                >
                  <form className="admin-form" onSubmit={assignLegalReview}>
                    <div className="form-grid">
                      <label>
                        Counsel name
                        <input
                          value={legalAssignmentForm.reviewer_name}
                          onChange={(event) => setLegalAssignmentForm({ ...legalAssignmentForm, reviewer_name: event.target.value })}
                          required
                        />
                      </label>
                      <label>
                        Counsel email
                        <input
                          type="email"
                          value={legalAssignmentForm.reviewer_email || ""}
                          onChange={(event) => setLegalAssignmentForm({ ...legalAssignmentForm, reviewer_email: event.target.value })}
                        />
                      </label>
                    </div>
                    <div className="form-grid">
                      <label>
                        Organization
                        <input
                          value={legalAssignmentForm.reviewer_organization || ""}
                          onChange={(event) => setLegalAssignmentForm({ ...legalAssignmentForm, reviewer_organization: event.target.value })}
                        />
                      </label>
                      <label>
                        Due date
                        <input
                          type="date"
                          value={legalAssignmentForm.due_at || ""}
                          onChange={(event) => setLegalAssignmentForm({ ...legalAssignmentForm, due_at: event.target.value })}
                        />
                      </label>
                    </div>
                    <div className="form-grid">
                      <label>
                        Practice jurisdiction
                        <input
                          value={legalAssignmentForm.reviewer_jurisdiction || ""}
                          onChange={(event) => setLegalAssignmentForm({ ...legalAssignmentForm, reviewer_jurisdiction: event.target.value })}
                          placeholder="North Macedonia"
                        />
                      </label>
                      <label>
                        Qualification reference
                        <input
                          value={legalAssignmentForm.qualification_reference || ""}
                          onChange={(event) => setLegalAssignmentForm({ ...legalAssignmentForm, qualification_reference: event.target.value })}
                          placeholder="Bar register or internal verification reference"
                        />
                      </label>
                    </div>
                    <label>
                      Review scope
                      <textarea
                        value={legalAssignmentForm.scope}
                        onChange={(event) => setLegalAssignmentForm({ ...legalAssignmentForm, scope: event.target.value })}
                        minLength={10}
                        required
                      />
                    </label>
                    <button className="secondary-button" type="submit">Assign Counsel Review</button>
                    {legalAssignmentStatus ? <p className="muted">{legalAssignmentStatus}</p> : null}
                  </form>
                  <div className="section-divider" />
                  <form className="admin-form" onSubmit={submitLegalReview}>
                    <p className="muted">
                      Lawyer verification requires a matching counsel assignment with a recorded jurisdiction and qualification reference.
                    </p>
                    <div className="form-grid">
                      <label>
                        Decision
                        <select
                          value={legalReviewForm.decision}
                          onChange={(event) => setLegalReviewForm({ ...legalReviewForm, decision: event.target.value })}
                        >
                          <option value="needs_review">Keep in review</option>
                          <option value="lawyer_verified">Lawyer verified</option>
                          <option value="official_source_confirmed">Official source confirmed</option>
                          <option value="outdated_possible">Possibly outdated</option>
                          <option value="unofficial_copy">Unofficial copy</option>
                        </select>
                      </label>
                      <label>
                        Reviewer name
                        <input
                          value={legalReviewForm.reviewer_name}
                          onChange={(event) => setLegalReviewForm({ ...legalReviewForm, reviewer_name: event.target.value })}
                          placeholder="Qualified reviewer"
                          required
                        />
                      </label>
                    </div>
                    <label>
                      Reviewer organization
                      <input
                        value={legalReviewForm.reviewer_organization || ""}
                        onChange={(event) => setLegalReviewForm({ ...legalReviewForm, reviewer_organization: event.target.value })}
                        placeholder="Law office, legal team, institution"
                      />
                    </label>
                    <label>
                      Review notes
                      <textarea
                        value={legalReviewForm.notes}
                        onChange={(event) => setLegalReviewForm({ ...legalReviewForm, notes: event.target.value })}
                        placeholder="What text/version was checked, amendment date, scope, and limitations"
                        minLength={10}
                        required
                      />
                    </label>
                    <button className="primary-button" type="submit">Record Review Decision</button>
                    {legalReviewStatus ? <p className="muted">{legalReviewStatus}</p> : null}
                  </form>
                </Panel>
              ) : null}

              <Panel eyebrow="Legal Library" title="Stored References" action={<Pill tone="gold">{legalDocumentData.length} refs</Pill>}>
                <div className="filter-row">
                  <input
                    value={legalSearch}
                    onChange={(event) => setLegalSearch(event.target.value)}
                    placeholder="Search laws, areas, article refs"
                  />
                </div>
                <div className="source-list">
                  {legalDocumentData.length ? (
                    legalDocumentData.map((document) => (
                      <article className="source-card" key={document.id}>
                        <div className="source-main">
                          <div>
                            <div className="card-meta">
                              <Pill tone={document.source_status === "lawyer_verified" || document.source_status === "official" ? "green" : "gold"}>
                                {document.source_status.replaceAll("_", " ")}
                              </Pill>
                              <Pill>{document.legal_area}</Pill>
                              <Pill>{Math.round(document.confidence_score * 100)}%</Pill>
                            </div>
                            {document.source_url ? (
                              <a href={document.source_url} target="_blank" rel="noreferrer">{document.title}</a>
                            ) : (
                              <strong>{document.title}</strong>
                            )}
                            <p>{document.summary || document.article_refs || "No summary saved."}</p>
                            <button
                              className="text-button"
                              type="button"
                              onClick={() => {
                                setSelectedLegalReviewId(document.id);
                                setLegalReviewStatus("");
                              }}
                            >
                              Review decision
                            </button>
                          </div>
                        </div>
                      </article>
                    ))
                  ) : (
                    <div className="empty-state">No legal references saved yet.</div>
                  )}
                </div>
              </Panel>
    </>
  );
}
