/** Press-conference preparation, and the briefings saved from it.
 *
 *  The party product: what to open with, which claims are strong enough to
 *  say out loud, what not to say until it is verified, the questions
 *  journalists will ask, and the drafts themselves in the client's language.
 *
 *  The saved-briefing views read payloads that were stored by earlier
 *  versions of this product, which is why they go through small payload
 *  readers rather than a type assertion: an old record is missing fields a
 *  new one has, and a briefing a client saved last month still has to open.
 */
import { useEffect, useState } from "react";
import {
  Bell,
  FileText,
  Folder,
  ShieldCheck,
} from "lucide-react";

import type {
  GroundingContract,
  PartyBriefing,
  PressQuestion,
  ResponseDraft,
  SavedBriefing,
  SavedBriefingInput,
} from "./api";
import { GroundingContractPanel, ResponseDraftVersionList } from "./responsePanels";
import {
  DRAFT_LANGUAGES,
  type DraftLanguage,
  Panel,
  Pill,
  claimStatusTone,
  contractTone,
  dateLabel,
  draftLanguageLabel,
  draftTone,
  readinessTone,
} from "./ui";

export function payloadText(payload: Record<string, unknown>, keys: string[], fallback = "No saved summary for this briefing.") {
  for (const key of keys) {
    const value = payload[key];
    if (typeof value === "string" && value.trim()) return value;
  }
  return fallback;
}

export function payloadList(payload: Record<string, unknown>, key: string) {
  const value = payload[key];
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

export function payloadObjectList(payload: Record<string, unknown>, key: string) {
  const value = payload[key];
  return Array.isArray(value) ? (value.filter((item) => item && typeof item === "object") as Array<Record<string, unknown>>) : [];
}

export function savedFinalStatement(payload: Record<string, unknown>) {
  if (typeof payload.final_statement === "string" && payload.final_statement.trim()) return payload.final_statement;
  const draftOutputs = payload.draft_outputs;
  if (draftOutputs && typeof draftOutputs === "object" && !Array.isArray(draftOutputs)) {
    const pressStatement = (draftOutputs as Record<string, unknown>).press_statement;
    if (typeof pressStatement === "string" && pressStatement.trim()) return pressStatement;
  }
  const draftResponses = payloadObjectList(payload, "draft_responses");
  const firstDraft = draftResponses.find((draft) => typeof draft.text === "string" && draft.text.trim());
  if (firstDraft && typeof firstDraft.text === "string") return firstDraft.text;
  if (typeof payload.copy_text === "string") return payload.copy_text;
  return "";
}

export function SavedBriefingDetail({
  briefing,
  onClose,
  onUpdate,
  onDuplicate,
  onExport,
  status,
}: {
  briefing: SavedBriefing;
  onClose: () => void;
  onUpdate: (briefingId: number, input: Partial<SavedBriefingInput>) => void;
  onDuplicate: (briefingId: number) => void;
  onExport: (briefingId: number) => void;
  status?: string;
}) {
  const [title, setTitle] = useState(briefing.title);
  const [topic, setTopic] = useState(briefing.topic || "");
  const [briefingStatus, setBriefingStatus] = useState(briefing.status || "active");
  const [folder, setFolder] = useState(briefing.folder || "briefings");
  const [tags, setTags] = useState((briefing.tags || []).join(", "));
  const [notes, setNotes] = useState(briefing.notes || "");
  const [finalStatement, setFinalStatement] = useState(savedFinalStatement(briefing.payload));
  useEffect(() => {
    setTitle(briefing.title);
    setTopic(briefing.topic || "");
    setBriefingStatus(briefing.status || "active");
    setFolder(briefing.folder || "briefings");
    setTags((briefing.tags || []).join(", "));
    setNotes(briefing.notes || "");
    setFinalStatement(savedFinalStatement(briefing.payload));
  }, [briefing.id, briefing.title, briefing.topic, briefing.status, briefing.folder, briefing.tags, briefing.notes, briefing.payload]);
  const payload = briefing.payload;
  const groundingContract = payloadGroundingContract(payload);
  const evidence = payloadObjectList(payload, "evidence_brief");
  const citations = payloadObjectList(payload, "citation_pack");
  const claimSupport = payloadObjectList(payload, "claim_support_matrix");
  const legalContext = payloadObjectList(payload, "legal_context");
  const draftResponses = payloadObjectList(payload, "draft_responses") as ResponseDraft[];
  const suggestedPoints = [
    ...payloadList(payload, "suggested_talking_points"),
    ...payloadList(payload, "recommended_actions"),
    ...payloadList(payload, "claims_to_verify"),
  ].slice(0, 8);

  return (
    <Panel
      eyebrow="Saved Briefing"
      title={briefing.title}
      action={<button className="text-button" type="button" onClick={onClose}>Close</button>}
    >
      <div className="stack">
        <div className="source-config-controls">
          <label className="wide-control">
            Title
            <input value={title} onChange={(event) => setTitle(event.target.value)} />
          </label>
          <label className="wide-control">
            Topic
            <input value={topic} onChange={(event) => setTopic(event.target.value)} />
          </label>
          <label>
            Folder
            <input value={folder} onChange={(event) => setFolder(event.target.value)} />
          </label>
          <label>
            Status
            <select value={briefingStatus} onChange={(event) => setBriefingStatus(event.target.value)}>
              <option value="active">Active</option>
              <option value="pinned">Pinned</option>
              <option value="archived">Archived</option>
            </select>
          </label>
          <label className="wide-control">
            Tags
            <input
              value={tags}
              onChange={(event) => setTags(event.target.value)}
              placeholder="press, economy, response"
            />
          </label>
          <label className="wide-control">
            Notes
            <textarea
              value={notes}
              onChange={(event) => setNotes(event.target.value)}
              placeholder="Internal prep notes for this briefing"
            />
          </label>
        </div>
        <div className="tag-row">
          <button
            className="text-button"
            type="button"
            onClick={() => onUpdate(briefing.id, {
              title,
              topic: topic || null,
              status: briefingStatus,
              folder: folder || "briefings",
              tags: tags.split(",").map((item) => item.trim()).filter(Boolean),
              notes: notes || null,
            })}
          >
            Save Changes
          </button>
          <button className="text-button" type="button" onClick={() => onDuplicate(briefing.id)}>
            Duplicate Template
          </button>
          <button className="text-button" type="button" onClick={() => onExport(briefing.id)}>
            Export PDF
          </button>
        </div>
        {status ? <p className="muted">{status}</p> : null}
        <div className="card-meta">
          <Pill tone="gold">{briefing.briefing_type.replaceAll("_", " ")}</Pill>
          <Pill tone={briefing.status === "pinned" ? "green" : briefing.status === "archived" ? "coral" : undefined}>
            {briefing.status || "active"}
          </Pill>
          {briefing.folder ? <Pill>{briefing.folder}</Pill> : null}
          <Pill>{briefing.source_article_ids.length} source items</Pill>
          <Pill>{dateLabel(briefing.created_at)}</Pill>
          {briefing.topic ? <Pill>{briefing.topic}</Pill> : null}
          {groundingContract ? <Pill tone={contractTone(groundingContract.decision)}>{groundingContract.decision}</Pill> : null}
          {(briefing.tags || []).map((tag) => <Pill key={`${briefing.id}-${tag}`}>{tag}</Pill>)}
        </div>
        <GroundingContractPanel contract={groundingContract} compact />
        {briefing.notes ? <p className="muted">{briefing.notes}</p> : null}
        <div className="drawer-section">
          <p className="eyebrow">Client-Ready Statement</p>
          <textarea
            className="statement-editor"
            value={finalStatement}
            onChange={(event) => setFinalStatement(event.target.value)}
            placeholder="Finalize the version you want to reuse, export, or bring into a press briefing."
          />
          <div className="tag-row">
            <button
              className="text-button"
              type="button"
              onClick={() => onUpdate(briefing.id, { payload: { ...payload, final_statement: finalStatement } })}
            >
              Save Final Statement
            </button>
          </div>
        </div>
        <p>
          {payloadText(payload, [
            "summary",
            "coverage_summary",
            "situation_summary",
            "headline",
            "recommended_posture",
          ])}
        </p>
        {evidence.length ? (
          <div className="draft-list">
            {evidence.slice(0, 5).map((item, index) => (
              <article className="draft-card" key={`${briefing.id}-evidence-${index}`}>
                <div className="card-meta">
                  {typeof item.source_name === "string" ? <Pill>{item.source_name}</Pill> : null}
                  {typeof item.published_at === "string" ? <Pill tone="gold">{dateLabel(item.published_at)}</Pill> : null}
                </div>
                <p>{String(item.claim || item.title || item.use_in_briefing || "Saved evidence item")}</p>
              </article>
            ))}
          </div>
        ) : null}
        {suggestedPoints.length ? (
          <ul className="response-list">
            {suggestedPoints.map((point) => (
              <li key={`${briefing.id}-${point}`}>{point}</li>
            ))}
          </ul>
        ) : null}
        {draftResponses.length ? (
          <ResponseDraftVersionList
            drafts={draftResponses}
            language="en"
            onLanguageChange={() => undefined}
          />
        ) : null}
        {claimSupport.length ? (
          <div className="drawer-section">
            <p className="eyebrow">Claim Support</p>
            <div className="draft-list">
              {claimSupport.slice(0, 6).map((item, index) => (
                <article className="draft-card" key={`${briefing.id}-claim-${index}`}>
                  <div className="card-meta">
                    {/* A burst is not corroboration, so it does not get the
                        green pill that says it is safe to use. */}
                    <Pill tone={claimStatusTone(String(item.status || ""))}>
                      {String(item.status || "unknown").replaceAll("_", " ")}
                    </Pill>
                    <Pill>{String(item.supporting_source_count || 0)} sources</Pill>
                  </div>
                  <strong>{String(item.claim || "Saved claim")}</strong>
                  <p>{String(item.safe_use || "Verify before public use.")}</p>
                </article>
              ))}
            </div>
          </div>
        ) : null}
        {citations.length ? (
          <div className="drawer-section">
            <p className="eyebrow">Citation Trail</p>
            <div className="draft-list">
              {citations.slice(0, 6).map((item, index) => (
                <article className="draft-card" key={`${briefing.id}-citation-${index}`}>
                  <div className="card-meta">
                    <Pill tone="green">[{String(item.label || index + 1)}]</Pill>
                    {typeof item.source_name === "string" ? <Pill>{item.source_name}</Pill> : null}
                    {typeof item.published_at === "string" ? <Pill tone="gold">{dateLabel(item.published_at)}</Pill> : null}
                  </div>
                  <p>{String(item.claim || item.inline || "Saved citation")}</p>
                  {typeof item.url === "string" ? <a href={item.url} target="_blank" rel="noreferrer">{item.url}</a> : null}
                </article>
              ))}
            </div>
          </div>
        ) : null}
        {legalContext.length ? (
          <div className="drawer-section">
            <p className="eyebrow">Legal Context Review</p>
            <div className="draft-list">
              {legalContext.slice(0, 5).map((item, index) => (
                <article className="draft-card" key={`${briefing.id}-legal-${index}`}>
                  <div className="card-meta">
                    <Pill tone={item.requires_lawyer_review ? "coral" : "gold"}>
                      {item.requires_lawyer_review ? "lawyer review" : String(item.status || "reference")}
                    </Pill>
                  </div>
                  <strong>{String(item.area || "Legal reference")}</strong>
                  <p>{String(item.safe_use || item.guidance || "Use only as a research lead until verified.")}</p>
                </article>
              ))}
            </div>
          </div>
        ) : null}
      </div>
    </Panel>
  );
}

/** Which of the evidence actually stands up, in three groups.
 *
 *  The briefing has computed this all along -- verified_facts,
 *  one_story_claims and single_source_claims, each decided by the
 *  independence gap rather than by counting outlets -- and nothing
 *  rendered any of it. A party preparing a press conference saw the
 *  evidence brief as one flat list, and the only judgement on screen
 *  was the claim matrix's, which called a burst "source supported".
 *  This is the distinction the product exists to draw, so it reads
 *  as three headings, strongest first, each saying plainly what the
 *  spokesperson may do with it. */
function evidenceStandingGroups(briefing: PartyBriefing) {
  return [
    {
      key: "verified",
      tone: "green",
      title: "Independently carried",
      guidance: "Another outlet published well after the first. Usable as a sourced point.",
      items: briefing.verified_facts ?? [],
    },
    {
      key: "one-story",
      tone: "gold",
      title: "One story, several desks",
      guidance:
        "Carried by several outlets inside the independence window. That is one report "
        + "travelling, not confirmation. Attribute it.",
      items: briefing.one_story_claims ?? [],
    },
    {
      key: "single",
      tone: "coral",
      title: "One outlet only",
      guidance: "Nobody else has carried this. Say who reported it, every time.",
      items: briefing.single_source_claims ?? [],
    },
  ].filter((group) => group.items.length);
}

/** The same three groups as text, for the clipboard. */
export function evidenceStandingLines(briefing: PartyBriefing): string[] {
  const groups = evidenceStandingGroups(briefing);
  if (!groups.length) return [];
  const lines = ["What stands up:"];
  for (const group of groups) {
    lines.push(`${group.title} (${group.items.length}) - ${group.guidance}`);
    for (const item of group.items.slice(0, 6)) {
      const published = String(item.published_at || "").slice(0, 10) || "no date";
      lines.push(
        `- ${item.claim} (${item.source_name}, ${published})`
        + (item.url ? ` ${item.url}` : ""),
      );
    }
  }
  lines.push("");
  return lines;
}

export function EvidenceStandingPanel({ briefing }: { briefing: PartyBriefing }) {
  const groups = evidenceStandingGroups(briefing);

  if (!groups.length) return null;

  return (
    <div className="drawer-section">
      <p className="eyebrow">What stands up</p>
      {groups.map((group) => (
        <div className="stack" key={group.key}>
          <div className="card-meta">
            <Pill tone={group.tone}>{group.title}</Pill>
            <Pill>{group.items.length}</Pill>
          </div>
          <p className="muted">{group.guidance}</p>
          <div className="draft-list">
            {group.items.slice(0, 4).map((item) => (
              <article className="draft-card" key={`${group.key}-${item.article_id}`}>
                <strong>{item.claim}</strong>
                <div className="card-meta">
                  <Pill>{item.source_name}</Pill>
                  <Pill>{String(item.published_at || "").slice(0, 10) || "no date"}</Pill>
                </div>
                {item.url ? (
                  <a href={item.url} target="_blank" rel="noreferrer">Open the original</a>
                ) : null}
              </article>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

export function BriefingReadinessPanel({ briefing }: { briefing: PartyBriefing }) {
  const unsupportedClaims = briefing.claim_support_matrix.filter((item) => item.status === "unsupported_by_current_data");
  // A burst counts as unconfirmed here too. Reading only
  // "single_source", the readiness gate stayed green for a claim four
  // outlets carried inside the independence gap.
  const singleSourceClaims = briefing.claim_support_matrix.filter(
    (item) => item.status === "single_source" || item.status === "same_moment",
  );
  const legalReviewClaims = briefing.claim_support_matrix.filter((item) => item.legal_review_required);
  const legalReviewRefs = briefing.legal_context.filter((item) => item.requires_lawyer_review);
  const sourceCount = briefing.confidence.source_count ?? 0;
  const articleCount = briefing.confidence.article_count ?? 0;
  const evidenceReady = sourceCount >= 2 && articleCount >= 3;
  const citationReady = briefing.citation_pack.length > 0;
  const verificationLoad = unsupportedClaims.length + singleSourceClaims.length + briefing.claims_to_verify.length;
  const legalLoad = legalReviewClaims.length + legalReviewRefs.length;
  const stopCount = unsupportedClaims.length + legalReviewClaims.length;
  const decision =
    stopCount > 0
      ? "Use as internal prep until verification/legal review is complete."
      : verificationLoad > 0 || legalLoad > 0 || !evidenceReady
        ? "Use a cautious briefing frame and label open items clearly."
        : "Ready for a sourced press-prep draft.";
  const decisionTone = stopCount > 0 ? "coral" : verificationLoad > 0 || legalLoad > 0 || !evidenceReady ? "gold" : "green";
  const checks = [
    {
      label: "Evidence depth",
      value: `${articleCount} articles / ${sourceCount} sources`,
      status: evidenceReady ? "pass" : "warn",
      detail: evidenceReady ? "Enough source depth for a briefing frame." : "Use broader terms or ingest more before making strong claims.",
    },
    {
      label: "Citation trail",
      value: `${briefing.citation_pack.length} citations`,
      status: citationReady ? "pass" : "warn",
      detail: citationReady ? "Every public claim should point to these sources." : "No citation pack is available for this briefing.",
    },
    {
      label: "Claim support",
      value: `${unsupportedClaims.length} unsupported, ${singleSourceClaims.length} unconfirmed`,
      status: unsupportedClaims.length ? "stop" : singleSourceClaims.length ? "warn" : "pass",
      detail: unsupportedClaims.length ? "Do not say unsupported claims externally." : "Unconfirmed claims need careful wording.",
    },
    {
      label: "Legal posture",
      value: `${legalLoad} review flags`,
      status: legalLoad ? "warn" : "pass",
      detail: legalLoad ? "Keep legal language as review guidance, not a conclusion." : "No extra legal-review flags in this pack.",
    },
  ] as const;

  return (
    <div className="decision-panel">
      <div className="decision-summary">
        <div>
          <p className="eyebrow">Briefing Readiness</p>
          <h3>{decision}</h3>
          {briefing.confidence.reason ? <p>{briefing.confidence.reason}</p> : null}
        </div>
        <Pill tone={decisionTone}>Confidence {briefing.confidence.score ?? "-"} / 100</Pill>
      </div>
      <div className="decision-grid">
        {checks.map((check) => (
          <article className={`decision-step ${check.status}`} key={check.label}>
            <Pill tone={readinessTone(check.status)}>{check.label}</Pill>
            <strong>{check.value}</strong>
            <p>{check.detail}</p>
          </article>
        ))}
      </div>
    </div>
  );
}

export function PartyBriefingStrategyPanel({ briefing }: { briefing: PartyBriefing }) {
  const strategy = briefing.briefing_strategy || {};
  const evidence = strategy.evidence_to_use ?? [];
  const avoid = strategy.claims_to_avoid ?? [];
  const questions = strategy.questions_to_answer_before_publish ?? [];
  const notes = strategy.operator_notes ?? [];
  const aiActions = strategy.ai_recommended_actions ?? [];
  const tone =
    strategy.decision === "hold" || strategy.public_posture?.toLowerCase().includes("internal")
      ? "coral"
      : strategy.decision === "ready"
        ? "green"
        : "gold";

  return (
    <div className="drawer-section response-strategy-panel">
      <div className="panel-header">
        <div>
          <p className="eyebrow">Press Strategy</p>
          <h3>{strategy.public_posture || "Cautious press-conference frame"}</h3>
        </div>
        <Pill tone={tone}>{strategy.decision || "caution"}</Pill>
      </div>
      <div className="response-summary-grid">
        <article>
          <span>Primary line</span>
          <strong>{strategy.primary_line || briefing.objective || briefing.topic}</strong>
          <p>{strategy.opening_frame || briefing.coverage_summary}</p>
        </article>
        <article>
          <span>Message angle</span>
          <strong>{strategy.message_angle || "Lead with source-backed facts"}</strong>
          <p>{strategy.publication_gate || "Keep legal and factual claims tied to source evidence."}</p>
        </article>
      </div>
      {evidence.length ? (
        <div className="strategy-block">
          <strong>Evidence to use first</strong>
          <div className="mini-source-list">
            {evidence.map((item) => (
              <a href={item.url || "#"} target="_blank" rel="noreferrer" key={`${item.label}-${item.claim}`}>
                [{item.label}] {item.source_name}: {item.claim}
              </a>
            ))}
          </div>
        </div>
      ) : null}
      <div className="persona-two-column">
        <div className="strategy-block">
          <strong>Do not say yet</strong>
          <ul className="response-list">
            {avoid.length ? avoid.slice(0, 6).map((item) => <li key={item}>{item}</li>) : <li>No extra blocked claims returned.</li>}
          </ul>
        </div>
        <div className="strategy-block">
          <strong>Before the press conference</strong>
          <ul className="response-list">
            {questions.length ? questions.slice(0, 5).map((item) => <li key={item}>{item}</li>) : <li>Verify source links, dates, names, and legal wording.</li>}
          </ul>
        </div>
      </div>
      {aiActions.length ? (
        <div className="strategy-block">
          <strong>AI recommended actions</strong>
          <ul className="response-list">
            {aiActions.slice(0, 5).map((item) => <li key={item}>{item}</li>)}
          </ul>
        </div>
      ) : null}
      {notes.length ? (
        <div className="tag-row">
          {notes.slice(0, 4).map((item) => <Pill tone="gold" key={item}>{item}</Pill>)}
        </div>
      ) : null}
    </div>
  );
}

/** The press-conference drafts the API already returns but nothing displayed. */

export function PressConferenceDrafts({ briefing }: { briefing: PartyBriefing }) {
  const drafts = briefing.draft_outputs || {};
  const generated = drafts.ai_evidence_bound_opening;
  const clientLanguage = (briefing.client?.language || "en") as DraftLanguage;
  const [language, setLanguage] = useState<DraftLanguage>(clientLanguage);
  useEffect(() => setLanguage(clientLanguage), [clientLanguage]);

  // Only the statement and the social post have per-language versions: the
  // rebuttal and the Q&A are notes to the spokesperson, not text to publish.
  const translated = drafts.translations?.[language];
  const written = [
    {
      label: "Press statement",
      text: (language === "en" ? undefined : translated?.press_statement) || drafts.press_statement,
      shown: translated?.press_statement && language !== "en" ? language : "en",
    },
    {
      label: "Short social response",
      text:
        (language === "en" ? undefined : translated?.short_social_response)
        || drafts.short_social_response,
      shown: translated?.short_social_response && language !== "en" ? language : "en",
    },
  ].filter((item) => item.text?.trim());
  const qaPrep = drafts.qa_prep ?? [];
  const rebuttal = drafts.attack_rebuttal?.trim();

  if (!written.length && !qaPrep.length && !generated && !rebuttal) return null;

  return (
    <div className="drawer-section">
      <p className="eyebrow">Press Conference Drafts</p>
      <div className="status-row compact-status">
        {DRAFT_LANGUAGES.map((item) => (
          <button
            className={`status-button ${language === item.code ? "is-active" : ""}`}
            key={item.code}
            type="button"
            onClick={() => setLanguage(item.code)}
          >
            {item.label}
          </button>
        ))}
      </div>
      <div className="draft-list">
        {generated ? (
          <article className="draft-card">
            <div className="card-meta">
              <Pill tone={draftTone(generated.status)}>
                {generated.status?.replaceAll("_", " ") || "internal review"}
              </Pill>
              <Pill tone="gold">evidence-bound opening</Pill>
              <Pill>{draftLanguageLabel(generated.language || "en")}</Pill>
            </div>
            <p>{generated.text}</p>
          </article>
        ) : null}
        {written.map((item) => (
          <article className="draft-card" key={item.label}>
            <div className="card-meta">
              <Pill tone="gold">{item.label}</Pill>
              <Pill>{draftLanguageLabel(item.shown)}</Pill>
              {item.shown !== language ? (
                <Pill tone="coral">{`no ${draftLanguageLabel(language)} version`}</Pill>
              ) : null}
            </div>
            <p>{item.text}</p>
          </article>
        ))}
      </div>
      {rebuttal ? (
        <div className="strategy-block">
          <strong>If attacked</strong>
          <p>{rebuttal}</p>
          <p className="muted">Guidance for whoever speaks, not a statement to publish.</p>
        </div>
      ) : null}
      {qaPrep.length ? (
        <div className="strategy-block">
          <strong>Likely questions</strong>
          <ul className="response-list">
            {qaPrep.map((item) => (
              <li key={item.question}>
                <strong>{item.question}</strong> {item.answer}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

/** The questions this briefing invites, hardest first.
 *
 *  Separate from the press drafts on purpose. The drafts are what the
 *  party intends to say; this is what they will be asked once they have
 *  said it, and the two are rehearsed differently -- one is read, the
 *  other has to be answered without notes.
 *
 *  Each question carries the weakness it came from rather than only the
 *  answer, because a speaker who knows why a question is coming can
 *  handle the version of it they did not anticipate.
 */
export function PressQuestionPanel({ briefing }: { briefing: PartyBriefing }) {
  const prepared = briefing.press_questions;
  if (!prepared?.questions.length) return null;

  const riskTone: Record<PressQuestion["risk"], string> = {
    high: "coral",
    medium: "gold",
    low: "default",
  };

  return (
    <Panel
      eyebrow="Expect to be asked"
      title={prepared.headline}
      className="span-2"
      action={
        <Pill tone={prepared.high_risk ? "coral" : "green"}>
          {`${prepared.high_risk} hard of ${prepared.questions_prepared}`}
        </Pill>
      }
    >
      <div className="stack">
        <div className="draft-list">
          {prepared.questions.map((item) => (
            <article className="draft-card" key={item.question}>
              <div className="card-meta">
                <Pill tone={riskTone[item.risk]}>{`${item.risk} risk`}</Pill>
              </div>
              <strong>{item.question}</strong>
              <p className="muted">{item.why_they_will_ask}</p>
              <p>{item.how_to_answer}</p>
              {item.evidence.length ? (
                <p className="muted">
                  {"Have ready: "}
                  {item.evidence.map((citation, index) => (
                    <span key={citation.url || index}>
                      {index ? ", " : ""}
                      {citation.url ? (
                        <a href={citation.url} target="_blank" rel="noreferrer">
                          {citation.source_name}
                        </a>
                      ) : citation.source_name}
                    </span>
                  ))}
                </p>
              ) : null}
            </article>
          ))}
        </div>
        <p className="muted">{prepared.note}</p>
      </div>
    </Panel>
  );
}

export function payloadGroundingContract(payload: Record<string, unknown>): GroundingContract | undefined {
  const value = payload.grounding_contract;
  if (value && typeof value === "object" && !Array.isArray(value)) return value as GroundingContract;
  return undefined;
}

export function PressPrepRunway({
  briefing,
  savedCount,
  onSave,
  onExport,
  onCopy,
}: {
  briefing?: PartyBriefing;
  savedCount: number;
  onSave: () => void;
  onExport: () => void;
  onCopy: () => void;
}) {
  const contract = briefing?.grounding_contract;
  const decision = contract?.decision || "not generated";
  const steps = [
    {
      label: "Minute 0-2",
      title: "Set the objective",
      detail: "Define topic, audience, requested outcome, and claims/opponents to check.",
      tone: "gold",
    },
    {
      label: "Minute 2-5",
      title: "Generate evidence",
      detail: briefing ? `${briefing.source_articles.length} source articles, ${briefing.citation_pack.length} citations.` : "Prepare a briefing to create evidence bullets and citations.",
      tone: briefing ? "green" : "gold",
    },
    {
      label: "Minute 5-8",
      title: "Clear risks",
      detail: contract ? `${contract.unsupported_claim_count ?? 0} unsupported, ${contract.legal_review_count ?? 0} legal-review items.` : "Read the grounding contract before anyone speaks.",
      tone: decision === "hold" ? "coral" : decision === "ready" ? "green" : "gold",
    },
    {
      label: "Minute 8-10",
      title: "Export the pack",
      detail: `${savedCount} saved prep packs available for reuse. Export/copy once the decision is acceptable.`,
      tone: briefing ? "green" : "gold",
    },
  ];
  return (
    <div className="runway-panel">
      <div className="runway-header">
        <div>
          <p className="eyebrow">10-Minute Press Prep</p>
          <h3>{briefing ? `${briefing.topic}: ${decision}` : "Generate a source-backed prep pack"}</h3>
        </div>
        <Pill tone={contractTone(decision)}>{decision}</Pill>
      </div>
      <div className="runway-steps">
        {steps.map((step) => (
          <article key={step.label}>
            <Pill tone={step.tone}>{step.label}</Pill>
            <strong>{step.title}</strong>
            <p>{step.detail}</p>
          </article>
        ))}
      </div>
      <div className="tag-row">
        <button className="text-button" type="button" onClick={onCopy} disabled={!briefing}>Copy</button>
        <button className="text-button" type="button" onClick={onSave} disabled={!briefing}>Save Prep Pack</button>
        <button className="primary-button inline-action" type="button" onClick={onExport}>Export PDF</button>
      </div>
    </div>
  );
}

export function SavedBriefingBoard({
  briefings,
  filter,
  statusFilter,
  typeFilter,
  folderFilter,
  onFilter,
  onStatusFilter,
  onTypeFilter,
  onFolderFilter,
  onOpen,
  onDuplicate,
  onExport,
}: {
  briefings: SavedBriefing[];
  filter: string;
  statusFilter: string;
  typeFilter: string;
  folderFilter: string;
  onFilter: (value: string) => void;
  onStatusFilter: (value: string) => void;
  onTypeFilter: (value: string) => void;
  onFolderFilter: (value: string) => void;
  onOpen: (briefing: SavedBriefing) => void;
  onDuplicate: (briefingId: number) => void;
  onExport: (briefingId: number) => void;
}) {
  const folders = Array.from(new Set(briefings.map((item) => item.folder).filter(Boolean) as string[])).sort();
  const types = Array.from(new Set(briefings.map((item) => item.briefing_type))).sort();
  const normalizedFilter = filter.trim().toLowerCase();
  const filtered = briefings.filter((briefing) => {
    const text = [
      briefing.title,
      briefing.topic || "",
      briefing.briefing_type,
      briefing.folder || "",
      ...(briefing.tags || []),
    ].join(" ").toLowerCase();
    if (normalizedFilter && !text.includes(normalizedFilter)) return false;
    if (statusFilter && (briefing.status || "active") !== statusFilter) return false;
    if (typeFilter && briefing.briefing_type !== typeFilter) return false;
    if (folderFilter && briefing.folder !== folderFilter) return false;
    return true;
  });

  return (
    <Panel eyebrow="Saved Work" title="Briefing and Case Board" className="span-2">
      <div className="stack">
        <div className="filter-row">
          <input
            className="board-search"
            value={filter}
            onChange={(event) => onFilter(event.target.value)}
            placeholder="Search saved briefings, cases, tags"
          />
          <select value={statusFilter} onChange={(event) => onStatusFilter(event.target.value)}>
            <option value="">All statuses</option>
            <option value="active">Active</option>
            <option value="pinned">Pinned</option>
            <option value="archived">Archived</option>
          </select>
          <select value={typeFilter} onChange={(event) => onTypeFilter(event.target.value)}>
            <option value="">All types</option>
            {types.map((type) => <option value={type} key={type}>{type.replaceAll("_", " ")}</option>)}
          </select>
          <select value={folderFilter} onChange={(event) => onFolderFilter(event.target.value)}>
            <option value="">All folders</option>
            {folders.map((folder) => <option value={folder} key={folder}>{folder}</option>)}
          </select>
        </div>
        <div className="brief-grid">
          <article className="brief-item">
            <FileText size={20} />
            <strong>{briefings.length}</strong>
            <p>total saved packs</p>
          </article>
          <article className="brief-item">
            <ShieldCheck size={20} />
            <strong>{briefings.filter((item) => item.status === "pinned").length}</strong>
            <p>pinned for reuse</p>
          </article>
          <article className="brief-item">
            <Bell size={20} />
            <strong>{filtered.length}</strong>
            <p>visible after filters</p>
          </article>
        </div>
        <div className="source-list">
          {filtered.length ? filtered.map((briefing) => {
            const contract = payloadGroundingContract(briefing.payload);
            return (
              <article className="source-card saved-board-card" key={`saved-board-${briefing.id}`}>
                <div className="source-main">
                  <div>
                    <div className="card-meta">
                      <Pill tone="gold">{briefing.briefing_type.replaceAll("_", " ")}</Pill>
                      <Pill tone={briefing.status === "pinned" ? "green" : briefing.status === "archived" ? "coral" : undefined}>
                        {briefing.status || "active"}
                      </Pill>
                      {briefing.folder ? <Pill>{briefing.folder}</Pill> : null}
                      {contract ? <Pill tone={contractTone(contract.decision)}>{contract.decision}</Pill> : null}
                      <Pill>{dateLabel(briefing.updated_at || briefing.created_at)}</Pill>
                    </div>
                    <strong>{briefing.title}</strong>
                    <p>{briefing.topic || payloadText(briefing.payload, ["coverage_summary", "situation_summary", "summary"], "Saved structured briefing.")}</p>
                    {contract ? (
                      <p className="muted">
                        {contract.article_count ?? 0} articles / {contract.source_count ?? 0} sources; {contract.unsupported_claim_count ?? 0} unsupported; {contract.legal_review_count ?? 0} legal review.
                      </p>
                    ) : null}
                    {briefing.tags?.length ? (
                      <div className="tag-row">
                        {briefing.tags.slice(0, 5).map((tag) => <Pill key={`${briefing.id}-board-${tag}`}>{tag}</Pill>)}
                      </div>
                    ) : null}
                  </div>
                  <div className="board-actions">
                    <button className="text-button" type="button" onClick={() => onOpen(briefing)}>Open</button>
                    <button className="text-button" type="button" onClick={() => onDuplicate(briefing.id)}>Duplicate</button>
                    <button className="text-button" type="button" onClick={() => onExport(briefing.id)}>Export</button>
                  </div>
                </div>
              </article>
            );
          }) : (
            <div className="empty-state">No saved work matches these filters.</div>
          )}
        </div>
      </div>
    </Panel>
  );
}
