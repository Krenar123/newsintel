/** The response pack, panel by panel.
 *
 *  Everything a client sees after "you are being accused of something":
 *  what the attack is, what may safely be asserted, whether it has happened
 *  before, the drafts themselves, and the gate that says whether any of it
 *  is ready to publish.
 *
 *  Each panel renders a slice of one ResponsePack and holds no state of its
 *  own, so the decision about what is safe to say stays on the server where
 *  it is tested.
 */
import type {
  AttackTimeline,
  GroundingContract,
  Precedent,
  ResponseDraft,
  ResponsePack,
} from "./api";
import {
  DRAFT_LANGUAGES,
  type DraftLanguage,
  Pill,
  contractTone,
  dateLabel,
  draftBody,
  draftLanguageLabel,
  draftShownLanguage,
  draftTone,
  readinessTone,
  termLabel,
} from "./ui";

export const PRECEDENT_LABELS: Record<Precedent["status"], string> = {
  repeat: "Happened before",
  first_occurrence: "First occurrence",
  not_enough_history: "Archive too short",
  no_allegation: "No allegation detected",
};

export const PRECEDENT_TONES: Record<Precedent["status"], string> = {
  repeat: "coral",
  first_occurrence: "green",
  not_enough_history: "gold",
  no_allegation: "default",
};

export function precedentLabel(status: Precedent["status"]) {
  return PRECEDENT_LABELS[status] ?? "Unknown";
}

export function PrecedentPanel({ precedent }: { precedent: Precedent }) {
  if (!precedent) return null;

  return (
    <div className="drawer-section">
      <p className="eyebrow">Has This Happened Before?</p>
      <div className="card-meta">
        <Pill tone={PRECEDENT_TONES[precedent.status] ?? "default"}>
          {precedentLabel(precedent.status)}
        </Pill>
        <Pill>{`${precedent.lookback_days} day lookback`}</Pill>
        {precedent.archive_starts ? (
          <Pill>{`archive from ${precedent.archive_starts}`}</Pill>
        ) : null}
      </div>
      <p>{precedent.headline}</p>
      <p className="muted">{precedent.guidance}</p>
      {precedent.episodes.length ? (
        <div className="draft-list">
          {precedent.episodes.map((episode) => (
            <article className="draft-card" key={episode.category}>
              <div className="card-meta">
                <Pill tone="gold">{episode.label}</Pill>
                <Pill>{`${episode.article_count} articles`}</Pill>
                <Pill>{`${episode.source_count} sources`}</Pill>
                {episode.days_since !== null && episode.days_since !== undefined ? (
                  <Pill>{`last ${episode.days_since} days ago`}</Pill>
                ) : null}
              </div>
              <ul className="response-list">
                {episode.examples.map((example) => (
                  <li key={example.article_id}>
                    <a href={example.url} target="_blank" rel="noreferrer">{example.title}</a>
                    {" "}
                    <span className="muted">
                      {example.source_name}
                      {example.published_at ? ` - ${example.published_at.slice(0, 10)}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            </article>
          ))}
        </div>
      ) : null}
      <p className="muted">{precedent.basis}</p>
    </div>
  );
}

export function ResponseDecisionGate({ pack }: { pack: ResponsePack }) {
  const sourceCount = pack.confidence.source_count ?? 0;
  const articleCount = pack.confidence.article_count ?? 0;
  const evidenceShown = pack.confidence.evidence_shown ?? articleCount;
  // Two different things, counted apart. Added together they double
  // counted: one of the advisories is "legal context includes
  // references that still require lawyer review", which stands for
  // the very references being added to it. The panel beside this one
  // reports the references alone, so the screen showed 11 and 7 for
  // the same backlog.
  const legalAdvisories = pack.legal_review_flags.length;
  const legalReferences = pack.legal_context.filter((item) => item.requires_lawyer_review).length;
  const legalFlags = legalAdvisories + legalReferences;
  const unsupportedClaims = pack.claim_support_matrix.filter((item) => item.status === "unsupported_by_current_data").length;
  const singleSourceClaims = pack.claim_support_matrix.filter((item) => item.status === "single_source").length;
  const hasDraft = pack.draft_responses.length > 0;
  const hasEvidence = pack.evidence_brief.length > 0 && pack.citation_pack.length > 0;
  const stopCount = unsupportedClaims + legalFlags;
  const decision =
    stopCount > 0
      ? "Hold public reply until legal/factual review is done."
      : !hasEvidence || sourceCount < 2
        ? "Use only a cautious holding response."
        : "Response draft is usable with citations attached.";
  const decisionTone = stopCount > 0 ? "coral" : !hasEvidence || sourceCount < 2 || singleSourceClaims ? "gold" : "green";
  const checks = [
    {
      label: "Evidence",
      value: `${articleCount} articles / ${sourceCount} sources`,
      status: hasEvidence && sourceCount >= 2 ? "pass" : "warn",
      detail: !hasEvidence
        ? "No source-backed evidence is available."
        : evidenceShown < articleCount
          ? `Attach the citation pack to any response. ${evidenceShown} of the ${articleCount} are listed below.`
          : "Attach the citation pack to any response.",
    },
    {
      label: "Open claims",
      value: `${pack.claims_to_verify.length} to verify`,
      status: pack.claims_to_verify.length ? "warn" : "pass",
      detail: pack.claims_to_verify.length ? "Keep these out of public copy." : "No extra verification items listed.",
    },
    {
      label: "Legal review",
      value: legalReferences
        ? `${legalAdvisories} advisories / ${legalReferences} references`
        : `${legalAdvisories} advisories`,
      status: legalFlags ? "stop" : "pass",
      detail: legalFlags ? "Route to legal review before final wording." : "No legal review blockers listed.",
    },
    {
      label: "Draft status",
      value: hasDraft ? `${pack.draft_responses.length} drafts` : "No draft",
      status: hasDraft ? "pass" : "warn",
      detail: hasDraft ? "Use the lowest-risk tone first." : "Generate or write a response before exporting.",
    },
  ] as const;

  return (
    <div className="decision-panel">
      <div className="decision-summary">
        <div>
          <p className="eyebrow">Response Decision Gate</p>
          <h3>{decision}</h3>
          <p>{pack.recommended_posture}</p>
        </div>
        <Pill tone={decisionTone}>{pack.severity}</Pill>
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

export function ResponseStrategyPanel({ pack }: { pack: ResponsePack }) {
  const strategy = pack.response_strategy || {};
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
          <p className="eyebrow">Response Strategy</p>
          <h3>{strategy.public_posture || "Cautious response plan"}</h3>
        </div>
        <Pill tone={tone}>{strategy.decision || "caution"}</Pill>
      </div>
      <div className="response-summary-grid">
        <article>
          <span>Primary line</span>
          <strong>{strategy.primary_line || pack.recommended_posture}</strong>
          <p>{strategy.safe_opening || pack.situation_summary}</p>
        </article>
        <article>
          <span>Angle</span>
          <strong>{strategy.response_angle || "Use cited facts only"}</strong>
          <p>{strategy.publication_gate || "Keep stronger claims internal until reviewed."}</p>
        </article>
      </div>
      {evidence.length ? (
        <div className="strategy-block">
          <strong>Evidence to use</strong>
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
          <strong>Do not claim yet</strong>
          <ul className="response-list">
            {avoid.length ? avoid.slice(0, 6).map((item) => <li key={item}>{item}</li>) : <li>No extra avoid-list items returned.</li>}
          </ul>
        </div>
        <div className="strategy-block">
          <strong>Before publishing</strong>
          <ul className="response-list">
            {questions.length ? questions.slice(0, 5).map((item) => <li key={item}>{item}</li>) : <li>Verify source links and legal wording.</li>}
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
          {notes.slice(0, 3).map((item) => <Pill tone="gold" key={item}>{item}</Pill>)}
        </div>
      ) : null}
    </div>
  );
}

export function ResponsePacketSummary({ pack, timeline }: { pack: ResponsePack; timeline?: AttackTimeline }) {
  const sourceCount = timeline?.source_count ?? pack.confidence.source_count ?? 0;
  const articleCount = pack.confidence.article_count ?? 0;
  const evidenceShown = pack.confidence.evidence_shown ?? articleCount;
  const attackCount = timeline?.attack_event_count ?? 0;
  const spreadLabel = termLabel(timeline?.spread_label) || (sourceCount > 1 ? "Multi source" : "Single source");
  const nextAction = pack.grounding_contract?.decision === "hold"
    ? "Do not publish a final reply until factual/legal review is complete."
    : pack.grounding_contract?.decision === "ready"
      ? "Use a cited, source-backed response and keep citation labels attached."
      : "Use a cautious holding line and keep stronger claims internal.";

  return (
    <div className="response-summary-grid">
      <article>
        <span>Decision</span>
        <strong>{termLabel(pack.grounding_contract?.decision) || "Caution"}</strong>
        <p>{nextAction}</p>
      </article>
      <article>
        <span>Source Depth</span>
        <strong>{sourceCount} sources</strong>
        <p>
          {articleCount} matched articles in the response window
          {evidenceShown < articleCount ? `, ${evidenceShown} shown below` : ""}.
        </p>
      </article>
      <article>
        <span>Spread</span>
        <strong>{spreadLabel}</strong>
        <p>{timeline?.timeline_summary || "Open the timeline to see first-seen, amplifiers, and attack signals."}</p>
      </article>
      <article>
        <span>Risk</span>
        <strong>{termLabel(pack.severity)}</strong>
        <p>{attackCount ? `${attackCount} attack-language events detected.` : "No attack-language timeline loaded yet."}</p>
      </article>
    </div>
  );
}

export function AttackTimelineContext({ timeline }: { timeline?: AttackTimeline }) {
  if (!timeline) return null;
  return (
    <div className="timeline-context">
      <div className="panel-header">
        <div>
          <p className="eyebrow">Attack Spread Context</p>
          <h3>{timeline.spread_label?.replaceAll("_", " ") || "Timeline loaded"}</h3>
        </div>
        <Pill tone={timeline.attack_event_count ? "coral" : "gold"}>{timeline.attack_event_count ?? 0} attack signals</Pill>
      </div>
      <p>{timeline.timeline_summary || "Timeline context is loaded for this response pack."}</p>
      <div className="card-meta">
        <Pill>{timeline.event_count} events</Pill>
        <Pill>{timeline.source_count ?? timeline.amplifiers.length} sources</Pill>
        <Pill>First {dateLabel(timeline.first_seen_at || timeline.first_seen?.event_at)}</Pill>
        <Pill>Latest {dateLabel(timeline.last_seen_at)}</Pill>
      </div>
      {timeline.recommended_urgency ? <p className="muted">{timeline.recommended_urgency}</p> : null}
    </div>
  );
}

export function ResponseDraftVersionList({
  drafts,
  language,
  onLanguageChange,
  onStatusChange,
  onCopy,
}: {
  drafts: ResponseDraft[];
  language: DraftLanguage;
  onLanguageChange: (language: DraftLanguage) => void;
  onStatusChange?: (draft: ResponseDraft, status: string) => void;
  onCopy?: (text: string) => void;
}) {
  if (!drafts.length) return <div className="empty-state">No draft responses available.</div>;
  return (
    <div className="draft-version-panel">
      <div className="draft-toolbar">
        <div>
          <p className="eyebrow">Draft Versions</p>
          <strong>Choose the safest public line from source-backed options.</strong>
        </div>
        <div className="status-row compact-status">
          {DRAFT_LANGUAGES.map((item) => (
            <button
              className={`status-button ${language === item.code ? "is-active" : ""}`}
              key={item.code}
              type="button"
              onClick={() => onLanguageChange(item.code)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>
      <div className="draft-list">
        {drafts.map((draft) => {
          const key = draft.version_id || `${draft.tone}-${draft.text}`;
          const text = draftBody(draft, language);
          return (
            <article className="draft-card draft-version-card" key={key}>
              <div className="card-meta">
                <Pill tone={draftTone(draft.status)}>{draft.status?.replaceAll("_", " ") || "internal review"}</Pill>
                <Pill tone="gold">{draft.tone}</Pill>
                {draft.public_readiness ? <Pill>{draft.public_readiness.replaceAll("_", " ")}</Pill> : null}
                {draft.risk_level ? <Pill>{draft.risk_level}</Pill> : null}
                {draftShownLanguage(draft, language) !== language ? (
                  <Pill tone="coral">{draftLanguageLabel(draftShownLanguage(draft, language))} only</Pill>
                ) : null}
              </div>
              {draft.use_case ? <p className="muted">{draft.use_case}</p> : null}
              <p>{text}</p>
              <div className="tag-row">
                {onStatusChange ? (
                  ["internal_review", "approved", "public_ready", "legal_review"].map((status) => (
                    <button
                      className={`status-button ${draft.status === status ? "is-active" : ""}`}
                      key={`${key}-${status}`}
                      type="button"
                      onClick={() => onStatusChange(draft, status)}
                    >
                      {status.replaceAll("_", " ")}
                    </button>
                  ))
                ) : null}
                {onCopy ? (
                  <button className="text-button" type="button" onClick={() => onCopy(text)}>
                    Copy Draft
                  </button>
                ) : null}
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}

export function GroundingContractPanel({ contract, compact = false }: { contract?: GroundingContract; compact?: boolean }) {
  if (!contract) return null;
  const decision = contract.decision || "caution";
  const checks = [
    {
      label: "Evidence",
      value: `${contract.article_count ?? 0} articles / ${contract.source_count ?? 0} sources`,
      status: contract.evidence_ready ? "pass" : "warn",
      detail: contract.evidence_ready ? "Enough source depth for a sourced draft." : "Use cautious language until more source depth exists.",
    },
    {
      label: "Citations",
      value: `${contract.citation_count ?? 0} citations`,
      status: contract.citation_ready ? "pass" : "warn",
      detail: contract.citation_ready ? "Attach citation labels to public claims." : "Do not publish without a citation trail.",
    },
    {
      label: "Blocked",
      value: `${contract.unsupported_claim_count ?? 0} unsupported`,
      status: contract.unsupported_claim_count ? "stop" : "pass",
      detail: contract.unsupported_claim_count ? "Blocked claims must stay internal." : "No unsupported claims flagged.",
    },
    {
      label: "Legal",
      value: `${contract.legal_review_count ?? 0} review items`,
      status: contract.legal_review_required ? "stop" : "pass",
      detail: contract.legal_review_required ? "Route legal wording for review." : "No legal blocker in this output.",
    },
  ] as const;

  return (
    <div className={`decision-panel ${compact ? "compact-decision" : ""}`}>
      <div className="decision-summary">
        <div>
          <p className="eyebrow">Grounding Contract</p>
          <h3>{decision.toUpperCase()}: {contract.public_use || "Use only with visible source citations."}</h3>
        </div>
        <Pill tone={contractTone(decision)}>{decision}</Pill>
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
      {contract.blocked_public_claims?.length ? (
        <div className="drawer-section">
          <p className="eyebrow">Blocked Public Claims</p>
          <ul className="response-list">
            {contract.blocked_public_claims.map((claim) => <li key={claim}>{claim}</li>)}
          </ul>
        </div>
      ) : null}
      {!compact && contract.rules?.length ? (
        <div className="tag-row">
          {contract.rules.slice(0, 5).map((rule) => <Pill key={rule}>{rule}</Pill>)}
        </div>
      ) : null}
    </div>
  );
}
