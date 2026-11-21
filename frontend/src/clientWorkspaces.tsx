import type { ComponentType, ReactNode } from "react";
import type {
  Article,
  AttackDetail,
  Client,
  ClientChatResponse,
  ClientDashboard,
  AgencyTriage,
  AttackChangeReport,
  AttackLine,
  VerificationDesk,
  VerificationStory,
  ClientDailyBrief,
  ReaderDigest,
  Incident,
  SavedBriefing,
  SavedTopicWatch,
} from "./api";
import { ArrowRight, BookOpenText, ExternalLink, MessageCircleQuestion, ShieldAlert } from "lucide-react";
import { Panel, Pill, Recommendations, severityTone } from "./ui";

export type ClientTab = "setup" | "briefs" | "risks" | "cases" | "reports";

export function clientMetricLabels(client?: Client, days = 30) {
  const labels: Record<string, Array<{ label: string; caption: string }>> = {
    political_figure: [
      { label: "Monitoring", caption: "people and topics" },
      { label: "Recent coverage", caption: "latest matched articles" },
      { label: "Open issues", caption: "watchlist items to review" },
      { label: "Evidence cases", caption: "saved incidents" },
    ],
    political_party: [
      { label: "Press scope", caption: "tracked issues" },
      { label: "Coverage", caption: `last ${days} days` },
      { label: "Opposition signals", caption: "needs review" },
      { label: "Briefing files", caption: "saved work" },
    ],
    pr_agency: [
      { label: "Client scope", caption: "tracked issues" },
      { label: "Coverage", caption: `last ${days} days` },
      { label: "Escalations", caption: "needs action" },
      { label: "Client cases", caption: "saved issues" },
    ],
    journalist: [
      { label: "Research scope", caption: "tracked leads" },
      { label: "Articles", caption: `last ${days} days` },
      { label: "Signals", caption: "worth checking" },
      { label: "Notebooks", caption: "saved research" },
    ],
    media_analyst: [
      { label: "Narratives", caption: "tracked themes" },
      { label: "Coverage", caption: `last ${days} days` },
      { label: "Movement", caption: "changing signals" },
      { label: "Analysis", caption: "saved work" },
    ],
    business_risk: [
      { label: "Screened", caption: "subjects and topics" },
      { label: "Coverage", caption: `last ${days} days` },
      { label: "Exposure", caption: "bearing on the assessment" },
      { label: "Files", caption: "saved due diligence" },
    ],
    diaspora: [
      { label: "My interests", caption: "followed topics" },
      { label: "Stories", caption: `last ${days} days` },
      { label: "Important", caption: "developments" },
      { label: "Saved", caption: "read later" },
    ],
  };
  return labels[client?.client_type || ""] ?? [
    { label: "Watchlist", caption: "tracked interests" },
    { label: "Matches", caption: `last ${days} days` },
    { label: "Risk", caption: "actionable signals" },
    { label: "Cases", caption: "saved incidents" },
  ];
}

/** A general reader's digest: what happened, who is in it, how confirmed it is.
 *  Deliberately plain. No severity, no watchlist, no recommended actions. */
function ReaderDigestPanel({
  digest,
}: {
  digest: ReaderDigest;
}) {
  const tone: Record<ReaderDigest["stories"][number]["confidence"], string> = {
    widely_reported: "green",
    reported_twice: "green",
    reported_once: "coral",
    unknown: "gold",
  };

  return (
    <Panel eyebrow="Your digest" title={digest.headline} className="span-2">
      <div className="stack">
        <p>{digest.summary}</p>
        {digest.stories.length ? (
          <div className="draft-list">
            {digest.stories.map((story) => (
              <article className="draft-card" key={story.article_id}>
                <strong>{story.what_happened}</strong>
                {story.who_is_involved.length ? (
                  <div className="tag-row">
                    {story.who_is_involved.map((name) => <Pill key={name}>{name}</Pill>)}
                  </div>
                ) : null}
                <p className="muted">{story.why_you_see_this}</p>
                <div className="card-meta">
                  <Pill tone={tone[story.confidence]}>{story.how_widely_reported}</Pill>
                </div>
                <a href={story.url} target="_blank" rel="noreferrer">
                  Read it on {story.source_name}
                </a>
                {story.also_reported_by?.length ? (
                  <p className="muted">
                    Also in your feed from {story.also_reported_by.join(", ")}.
                  </p>
                ) : null}
              </article>
            ))}
          </div>
        ) : null}
        <p className="muted">{digest.note}</p>
      </div>
    </Panel>
  );
}

/** An agency's morning: which account needs them, most urgent first.
 *  Ordered by movement rather than size, so a story that broke today
 *  outranks one they have been handling all week. */
function AgencyDeskPanel({
  triage,
}: {
  triage: AgencyTriage;
}) {
  const statusTone: Record<AgencyTriage["desks"][number]["status"], string> = {
    needs_attention: "coral",
    monitor: "gold",
    quiet: "green",
  };
  const movementTone: Record<AgencyTriage["desks"][number]["movement"], string> = {
    new: "coral",
    rising: "coral",
    steady: "default",
    fading: "green",
  };

  return (
    <Panel
      eyebrow="Client desk"
      title={triage.headline}
      className="span-2"
      action={
        <Pill tone={triage.needs_attention ? "coral" : "green"}>
          {`${triage.needs_attention} of ${triage.accounts_with_coverage} need attention`}
        </Pill>
      }
    >
      <div className="stack">
        {triage.desks.length ? (
          <div className="draft-list">
            {triage.desks.map((desk) => (
              <article className="draft-card" key={desk.watchlist_item_id}>
                <div className="card-meta">
                  <Pill tone={statusTone[desk.status]}>
                    {desk.status.replaceAll("_", " ")}
                  </Pill>
                  <Pill tone={movementTone[desk.movement]}>{desk.movement}</Pill>
                  {desk.attack_count ? (
                    <Pill tone="coral">{`${desk.attack_count} with attack language`}</Pill>
                  ) : null}
                </div>
                <strong>{desk.label}</strong>
                {desk.latest_headline ? (
                  <p className="muted">
                    {desk.latest_headline}
                    {desk.latest_source ? ` - ${desk.latest_source}` : ""}
                  </p>
                ) : null}
                {/* `what_to_send` is a standalone paragraph for a client
                    email, so it restates the movement and attack counts on
                    purpose. Unlabelled it read as the card repeating itself
                    -- "5 new, nothing in the window before." as a pill and
                    again two lines down. Saying what it is for makes the
                    repetition the point rather than a glitch. */}
                <div className="drawer-section">
                  <p className="eyebrow">Paste into the client update</p>
                  <p>{desk.what_to_send}</p>
                </div>
              </article>
            ))}
          </div>
        ) : (
          <div className="empty-state">No matched coverage for any account in this window.</div>
        )}
        <p className="muted">{triage.note}</p>
      </div>
    </Panel>
  );
}

/** A reporter's first question before publishing: which of these am I
 *  taking on trust?
 *
 *  Ordered weakest-confirmation first, and within that by how far the
 *  story has already travelled, because a thin story that is already
 *  everywhere is the one most likely to be repeated before anyone
 *  checks it. The same-moment outlets are listed separately from the
 *  later ones on purpose: that split is the whole point, and collapsing
 *  it back into one source count would undo it.
 */
function VerificationDeskPanel({
  desk,
}: {
  desk: VerificationDesk;
}) {
  const verdictTone: Record<VerificationStory["verdict"], string> = {
    confirm_first: "coral",
    check_attribution: "gold",
    safe_to_cite: "green",
  };
  const verdictLabel: Record<VerificationStory["verdict"], string> = {
    confirm_first: "confirm first",
    check_attribution: "check attribution",
    safe_to_cite: "safe to cite",
  };

  return (
    <Panel
      eyebrow="Verification desk"
      title={desk.headline}
      className="span-2"
      action={
        <Pill tone={desk.needs_confirmation ? "coral" : desk.needs_attribution_check ? "gold" : "green"}>
          {`${desk.needs_confirmation} unconfirmed of ${desk.stories_checked}`}
        </Pill>
      }
    >
      <div className="stack">
        {desk.stories.length ? (
          <div className="draft-list">
            {desk.stories.map((story) => (
              <article className="draft-card" key={story.cluster_id}>
                <div className="card-meta">
                  <Pill tone={verdictTone[story.verdict]}>{verdictLabel[story.verdict]}</Pill>
                  <Pill>{`${story.original_source_count} outlet${story.original_source_count === 1 ? "" : "s"}`}</Pill>
                  {story.independent_sources.length ? (
                    <Pill tone="green">
                      {`${story.independent_sources.length} published later`}
                    </Pill>
                  ) : null}
                  {story.aggregator_source_count ? (
                    <Pill tone="gold">{`${story.aggregator_source_count} aggregator`}</Pill>
                  ) : null}
                </div>
                <strong>{story.title}</strong>
                <p>{story.why}</p>
                <p className="muted">{story.what_to_check}</p>
                {story.same_moment_sources.length ? (
                  <p className="muted">
                    {/* same_moment_sources always holds the first
                        outlet, so one entry is a paper reporting
                        alone, not a cluster. "Published together:
                        Portal A" was printed for three of four rows,
                        including the one the desk had just called
                        single-source. */}
                    {story.same_moment_sources.length > 1
                      ? `Published together: ${story.same_moment_sources.join(", ")}`
                      : `First reported by ${story.same_moment_sources[0]}`}
                    {story.independent_sources.length
                      ? `. Later: ${story.independent_sources.join(", ")}.`
                      : "."}
                  </p>
                ) : null}
              </article>
            ))}
          </div>
        ) : (
          <div className="empty-state">No matched stories to check in this window.</div>
        )}
        <p className="muted">{desk.note}</p>
      </div>
    </Panel>
  );
}

/** What changed about this person since the window before.
 *
 *  Organised by line of attack rather than by article, because that is
 *  the unit the figure has to answer. A returning accusation has to
 *  match whatever was said the first time -- a changed line becomes the
 *  story -- and a new one has nothing to contradict, so the state badge
 *  carries more weight here than the count beside it.
 *
 *  Quiet lines are kept and shown last. Knowing an accusation stopped is
 *  what lets someone stop spending attention on it.
 */
function AttackChangePanel({
  report,
}: {
  report: AttackChangeReport;
}) {
  const stateTone: Record<AttackLine["state"], string> = {
    new: "coral",
    escalating: "coral",
    recurring: "gold",
    quiet: "green",
  };
  const stateLabel: Record<AttackLine["state"], string> = {
    new: "new",
    escalating: "spreading",
    recurring: "same as before",
    quiet: "stopped",
  };

  return (
    <Panel
      eyebrow="Since last time"
      title={report.headline}
      className="span-2"
      action={
        <Pill tone={report.new_lines || report.escalating_lines ? "coral" : "green"}>
          {`${report.new_lines} new of ${report.lines_tracked}`}
        </Pill>
      }
    >
      <div className="stack">
        {report.lines.length ? (
          <div className="draft-list">
            {report.lines.map((line) => (
              <article className="draft-card" key={line.theme}>
                <div className="card-meta">
                  <Pill tone={stateTone[line.state]}>{stateLabel[line.state]}</Pill>
                  <Pill>
                    {`${line.article_count} now, ${line.previous_article_count} before`}
                  </Pill>
                  {line.new_outlets.length ? (
                    <Pill tone="coral">{`new in ${line.new_outlets.join(", ")}`}</Pill>
                  ) : null}
                  {line.new_attackers.length ? (
                    <Pill tone="coral">{`${line.new_attackers.join(", ")} is new`}</Pill>
                  ) : null}
                </div>
                <strong>{line.theme.replaceAll("_", " ")}</strong>
                <p>{line.what_it_means}</p>
                {line.attackers.length ? (
                  <p className="muted">{`Named: ${line.attackers.join(", ")}.`}</p>
                ) : null}
                {line.latest_headline ? (
                  <p className="muted">
                    {line.latest_url ? (
                      <a href={line.latest_url} target="_blank" rel="noreferrer">
                        {line.latest_headline}
                      </a>
                    ) : line.latest_headline}
                    {line.latest_source ? ` - ${line.latest_source}` : ""}
                  </p>
                ) : null}
              </article>
            ))}
          </div>
        ) : (
          <div className="empty-state">No attack language matched in this window.</div>
        )}
        <p className="muted">{report.note}</p>
      </div>
    </Panel>
  );
}

type PanelProps = {
  eyebrow?: string;
  title: string;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
};

type PillProps = {
  children: ReactNode;
  tone?: string;
};

export type ClientWorkspaceComponents = {
  ArticleCard: ComponentType<{ article: Article; onInspect?: (article: Article) => void }>;
  RiskCard: ComponentType<{
    item: ClientDashboard["risk_items"][number];
    researchMode?: boolean;
    readerMode?: boolean;
    onResponsePack?: (watchlistItemId: number) => void;
    onTimeline?: (watchlistItemId: number) => void;
    onSaveCase?: (watchlistItemId: number) => void;
    onCreateAlert?: (watchlistItemId: number) => void;
  }>;
  IncidentCard: ComponentType<{ incident: Incident; onOpen?: (incident: Incident) => void }>;
};

type DateLabel = (value?: string | null) => string;

type WorkspaceSharedProps = {
  components: ClientWorkspaceComponents;
  dateLabel: DateLabel;
  triage?: AgencyTriage;
  verification?: VerificationDesk;
  changes?: AttackChangeReport;
};

export function clientTabItems(client?: Client, staffAccess = false): Array<{ id: ClientTab; label: string; detail: string }> {
  if (client?.client_type === "political_figure") {
    return [
      { id: "briefs", label: "Today", detail: "Your daily briefing" },
      { id: "reports", label: "Mentions", detail: "Everything said about you" },
      { id: "risks", label: "Risks", detail: "Claims that need a decision" },
      { id: "cases", label: "Cases", detail: "Saved evidence and responses" },
      ...(staffAccess ? [{ id: "setup" as ClientTab, label: "Monitoring", detail: "Watchlist and alerts" }] : []),
    ];
  }
  if (client?.client_type === "political_party") {
    return [
      ...(staffAccess ? [{ id: "setup" as ClientTab, label: "Setup", detail: "Configure party monitoring" }] : []),
      { id: "briefs", label: "War Room", detail: "Ask, brief, and prepare press conference material" },
      { id: "risks", label: "Opposition", detail: "Response and attack signals" },
      { id: "cases", label: "Cases", detail: "Saved incidents" },
      { id: "reports", label: "Archive", detail: "Saved chats, reports, and source trail" },
    ];
  }
  if (client?.client_type === "pr_agency") {
    return [
      ...(staffAccess ? [{ id: "setup" as ClientTab, label: "Setup", detail: "Configure agency clients" }] : []),
      { id: "briefs", label: "Client Desk", detail: "Ask about accounts, stories, and next actions" },
      { id: "risks", label: "Risks", detail: "Escalations and sensitive coverage" },
      { id: "cases", label: "Cases", detail: "Saved client issues" },
      { id: "reports", label: "Deliverables", detail: "Saved chats, briefs, and reports" },
    ];
  }
  if (client?.client_type === "journalist" || client?.client_type === "media_analyst") {
    return [
      ...(staffAccess ? [{ id: "setup" as ClientTab, label: "Setup", detail: "Configure research scope" }] : []),
      { id: "briefs", label: "Research", detail: "Ask questions and inspect source-backed answers" },
      { id: "risks", label: "Signals", detail: "Trends, risks, and narrative movement" },
      { id: "cases", label: "Notebooks", detail: "Saved research cases" },
      { id: "reports", label: "Source Trail", detail: "Portals, citations, and saved outputs" },
    ];
  }
  if (client?.client_type === "business_risk") {
    return [
      ...(staffAccess ? [{ id: "setup" as ClientTab, label: "Setup", detail: "Configure screened subjects" }] : []),
      { id: "briefs", label: "Screening", detail: "Ask about subjects, exposure, and what is on the record" },
      { id: "risks", label: "Exposure", detail: "What bears on the assessment" },
      { id: "cases", label: "Files", detail: "Saved due-diligence files" },
      { id: "reports", label: "Evidence", detail: "Sources, citations, and exports" },
    ];
  }
  if (client?.client_type === "diaspora") {
    return [
      ...(staffAccess ? [{ id: "setup" as ClientTab, label: "Setup", detail: "Configure digest interests" }] : []),
      { id: "briefs", label: "Digest", detail: "Simple answers about what matters today" },
      { id: "risks", label: "Important", detail: "High-signal developments" },
      { id: "cases", label: "Saved", detail: "Saved topics and questions" },
      { id: "reports", label: "Sources", detail: "Where the news came from" },
    ];
  }
  return [
    ...(staffAccess ? [{ id: "setup" as ClientTab, label: "Setup", detail: "Configure this client" }] : []),
    { id: "briefs", label: "Briefs", detail: "Daily summary and saved topics" },
    { id: "risks", label: "Risks", detail: "Alerts and response items" },
    { id: "cases", label: "Cases", detail: "Saved incidents" },
    { id: "reports", label: "Reports", detail: "PDFs and subscriptions" },
  ];
}

function sourceBreakdownFromArticles(articles: Article[]) {
  const map = new Map<string, { name: string; count: number; latest?: string | null; samples: Article[] }>();
  for (const article of articles) {
    const name = article.source_name || article.platform_account_name || "Unknown";
    const current = map.get(name) ?? { name, count: 0, latest: null, samples: [] };
    const articleDate = article.published_at || article.fetched_at || article.ingested_at;
    current.count += 1;
    if (articleDate && (!current.latest || articleDate > current.latest)) current.latest = articleDate;
    if (current.samples.length < 3) current.samples.push(article);
    map.set(name, current);
  }
  return Array.from(map.values()).sort((a, b) => b.count - a.count || (b.latest || "").localeCompare(a.latest || ""));
}

function attackReasonSummary(item?: ClientDashboard["risk_items"][number]) {
  if (!item) return "No active attack pattern is visible in the current data window.";
  const categories = Object.entries(item.attack_categories || {})
    .sort(([, a], [, b]) => b - a)
    .slice(0, 3)
    .map(([category, count]) => `${category.replaceAll("_", " ")} (${count})`);
  if (categories.length) {
    return `The current pattern is mainly about ${categories.join(", ")}. Treat this as a signal from article language, not a final legal conclusion.`;
  }
  if (item.negative_count) {
    return `${item.negative_count} matched items carry negative sentiment, but the exact attack theme needs source review.`;
  }
  return "The item is high-volume or widely spread, but no strong attack category is detected yet.";
}

const ATTACK_THEME_LABELS: Record<string, string> = {
  corruption: "allegations about corruption",
  crime_legal: "legal or criminal allegations",
  dishonesty: "claims about honesty or misleading statements",
  competence: "criticism of competence and performance",
  ethics_nepotism: "ethics, nepotism, or conflict-of-interest claims",
  abuse_of_power: "claims about abuse of office or authority",
  policy_failure: "criticism of policy decisions or results",
  conflict_of_interest: "claims about conflicts of interest",
  personal_attack: "personal criticism",
};

function attackThemes(item?: ClientDashboard["risk_items"][number]) {
  if (!item) return [];
  return Object.entries(item.attack_categories || {})
    .sort(([, left], [, right]) => right - left)
    .slice(0, 3)
    .map(([category]) => ATTACK_THEME_LABELS[category] || category.replaceAll("_", " "));
}

function attackExplanation(item?: ClientDashboard["risk_items"][number]) {
  if (!item) return "No active allegation is supported by the current source trail.";
  const themes = attackThemes(item);
  if (!themes.length) {
    return `${item.attack_count} report${item.attack_count === 1 ? "" : "s"} contain targeted negative language. Open the sources before deciding whether a response is needed.`;
  }
  return `The current criticism focuses on ${themes.join(", ")}. This is a media-language signal, not a verified finding or legal conclusion.`;
}

function uniqueAttackDetails(items: ClientDashboard["risk_items"]) {
  const details = new Map<number, AttackDetail>();
  for (const item of items) {
    for (const detail of item.attack_details || []) {
      if (!details.has(detail.article_id)) details.set(detail.article_id, detail);
    }
  }
  return Array.from(details.values()).sort((left, right) =>
    (right.published_at || "").localeCompare(left.published_at || ""),
  );
}

function sourceBreakdownFromAttacks(details: AttackDetail[]) {
  const map = new Map<string, { name: string; count: number; latest?: string | null; samples: AttackDetail[] }>();
  for (const detail of details) {
    const name = detail.reported_by || "Unknown";
    const current = map.get(name) ?? { name, count: 0, latest: null, samples: [] };
    current.count += 1;
    if (detail.published_at && (!current.latest || detail.published_at > current.latest)) current.latest = detail.published_at;
    if (current.samples.length < 3) current.samples.push(detail);
    map.set(name, current);
  }
  return Array.from(map.values()).sort((left, right) => right.count - left.count || (right.latest || "").localeCompare(left.latest || ""));
}

function prAgencyWorkflowStrategy(
  clientDash: ClientDashboard,
  topRisk: ClientDashboard["risk_items"][number] | undefined,
  sourceBreakdown: ReturnType<typeof sourceBreakdownFromArticles>,
) {
  const topSource = sourceBreakdown[0];
  // Only the account this update is about. An agency's workspace holds
  // every account at once, and this list -- headed "Evidence to attach"
  // under a line naming one client -- was built from the whole book, so
  // a bank's update came with another client's corruption coverage
  // attached. Matching on the account name keeps the panel to articles
  // that actually mention it; a topic account with no mention in the
  // title or entity list contributes nothing rather than somebody else.
  const accountName = topRisk?.label?.toLowerCase();
  const evidence = (accountName
    ? clientDash.recent_articles.filter((article) =>
        (article.title || "").toLowerCase().includes(accountName)
        || (article.entities || []).some(
          (entity) => entity.name.toLowerCase() === accountName,
        ))
    : []
  ).slice(0, 5).map((article) => ({
    source: article.source_name || "Unknown",
    title: article.title,
    url: article.url,
  }));
  const publicPosture = topRisk?.severity === "critical" || topRisk?.severity === "high"
    ? "Client escalation update"
    : topRisk
      ? "Monitored client update"
      : "Routine reputation watch";
  const primaryLine = topRisk
    ? `${clientDash.client.name} should frame the update around ${topRisk.label}: ${topRisk.recommended_action}`
    : `${clientDash.client.name} has no urgent risk item in the current window; send a short monitoring update only if the client expects daily reporting.`;
  const publicationGate = topRisk?.attack_count
    ? "Do not send a strong rebuttal to the client until the response pack and original URLs are reviewed."
    : "Use this as a client update, not as public-facing copy.";

  return {
    publicPosture,
    primaryLine,
    messageAngle: topRisk ? attackReasonSummary(topRisk) : "Summarize source spread and keep the tone calm.",
    publicationGate,
    evidence,
    claimsToAvoid: [
      "Do not say an outlet attacked the client unless the source text clearly supports that wording.",
      "Do not imply legal wrongdoing, corruption, or criminality without official documents.",
      "Do not present single-source items as confirmed reputation damage.",
      "Do not send public response copy without checking dates, names, and URLs.",
    ],
    questions: [
      "Which portal or journalist matters most for this client?",
      "Is this single-source, multi-source, or broad spread?",
      "Does the client need a quiet monitoring note, direct outreach, or public response?",
      "Which cited article should the account manager attach?",
    ],
    notes: [
      `${clientDash.metrics.matched_articles} matched articles`,
      `${sourceBreakdown.length} sources`,
      topSource ? `Top source: ${topSource.name}` : "No source spread yet",
    ],
  };
}

function personaWorkflowPlan(
  clientDash: ClientDashboard,
  topRisk: ClientDashboard["risk_items"][number] | undefined,
  sourceBreakdown: ReturnType<typeof sourceBreakdownFromArticles>,
) {
  const type = clientDash.client.client_type || "client";
  const topSource = sourceBreakdown[0]?.name || "No source leader yet";
  const riskLabel = topRisk?.label || "No urgent risk";
  const riskAction = topRisk?.recommended_action || "Keep monitoring and ask NewsIntel when a new question appears.";
  const common = {
    metric: `${clientDash.metrics.matched_articles} matched articles`,
    source: `${sourceBreakdown.length} sources`,
    topSource,
  };

  const plans: Record<string, { title: string; cards: Array<{ label: string; title: string; detail: string }> }> = {
    political_party: {
      title: "Press conference flow",
      cards: [
        { label: "1", title: "Choose the issue", detail: "Start with a topic, opponent claim, or public question the party must answer." },
        { label: "2", title: "Check evidence", detail: `${common.metric}. Use citations and mark single-source or legal-review claims clearly.` },
        { label: "3", title: "Prepare response", detail: "Generate the briefing, review the press strategy, then export or save the final pack." },
      ],
    },
    pr_agency: {
      title: "Client reputation flow",
      cards: [
        { label: "1", title: "Find the client issue", detail: `${riskLabel}. Decide whether this is monitoring, escalation, or public response.` },
        { label: "2", title: "Attach evidence", detail: `${common.source}. Lead with ${common.topSource} only if the original article supports the client update.` },
        { label: "3", title: "Send safely", detail: riskAction },
      ],
    },
    journalist: {
      title: "Research flow",
      cards: [
        { label: "1", title: "Ask the question", detail: "Start with a person, institution, topic, date, or source you want to verify." },
        { label: "2", title: "Follow the trail", detail: `${common.source}. Check source spread before treating a story as established.` },
        { label: "3", title: "Save leads", detail: "Use citations, connected entities, and cases as a research notebook." },
      ],
    },
    media_analyst: {
      title: "Country signal flow",
      cards: [
        { label: "1", title: "Spot movement", detail: "Review narratives, risk items, and entity momentum before drawing conclusions." },
        { label: "2", title: "Check spread", detail: `${common.metric} across ${common.source}; separate broad spread from isolated reporting.` },
        { label: "3", title: "Explain change", detail: "Use chat to compare what changed since the previous period." },
      ],
    },
    business_risk: {
      title: "Screening flow",
      cards: [
        { label: "1", title: "Open the subject", detail: `${riskLabel}. Separate what is alleged from what is on the record.` },
        { label: "2", title: "Trace the reporting", detail: `${common.source}. A claim repeated by four outlets is still one claim until someone confirms it.` },
        { label: "3", title: "Put it in the file", detail: "Record the source, the date and the URL beside the finding, not the summary." },
      ],
    },
    diaspora: {
      title: "Simple digest flow",
      cards: [
        { label: "1", title: "Read the simple answer", detail: "Start with the assistant summary instead of opening every portal." },
        { label: "2", title: "See who matters", detail: "Check people, parties, institutions, and sources involved in the story." },
        { label: "3", title: "Open originals", detail: "Use source links when you want the full article or local context." },
      ],
    },
  };

  return plans[type] ?? {
    title: "Client intelligence flow",
    cards: [
      { label: "1", title: "Ask", detail: "Ask about latest mentions, risk, sources, or what changed." },
      { label: "2", title: "Verify", detail: "Use citations, dates, source spread, and legal warnings before acting." },
      { label: "3", title: "Save", detail: "Save important chats, cases, reports, and evidence for later." },
    ],
  };
}

function personaWorkspaceConfig(client?: Client) {
  const type = client?.client_type || "client";
  const configs: Record<string, {
    eyebrow: string;
    title: string;
    description: string;
    chatTitle: string;
    chatDescription: string;
    placeholder: string;
    prompts: string[];
    actionLabel: string;
  }> = {
    political_party: {
      eyebrow: "Party War Room",
      title: "Prepare the next public move",
      description: "Ask about topics, opponents, source spread, and press-conference angles. Keep answers sourced before anyone speaks.",
      chatTitle: "Ask about the political situation",
      chatDescription: "Ask what happened, which portals carried it, what opponents are saying, or how to shape a press conference.",
      placeholder: "Example: Prepare a press conference angle on the latest opposition claims.",
      prompts: [
        "What should we know before a press conference?",
        "What are opponents saying about us?",
        "Which stories are spreading across portals?",
        "Give me sourced talking points.",
      ],
      actionLabel: "Generate Brief",
    },
    pr_agency: {
      eyebrow: "PR Agency Desk",
      title: "Manage client reputation from one place",
      description: "Ask about client mentions, sensitive coverage, source spread, and what needs escalation today.",
      chatTitle: "Ask about clients and reputation",
      chatDescription: "Use the chat to understand client mentions, risks, and what to send as a client-ready update.",
      placeholder: "Example: Which client topic needs attention today?",
      prompts: [
        "Which client issue needs attention today?",
        "Who is mentioning our client the most?",
        "What should we include in a client update?",
        "Which stories are single-source risks?",
      ],
      actionLabel: "Prepare Update",
    },
    journalist: {
      eyebrow: "Journalist Research Desk",
      title: "Find the story, source trail, and context",
      description: "Ask research questions and use citations, source spread, and entities as a reporting map.",
      chatTitle: "Ask a research question",
      chatDescription: "Ask about people, institutions, story spread, dates, source reliability, and connected entities.",
      placeholder: "Example: What sources reported this story and who is connected?",
      prompts: [
        "What are the strongest stories today?",
        "Which sources reported this?",
        "Who are the connected entities?",
        "What needs independent verification?",
      ],
      actionLabel: "Open Research",
    },
    media_analyst: {
      eyebrow: "Media Analyst Console",
      title: "Understand what is moving in the country",
      description: "Ask about narratives, source behavior, entity momentum, and how coverage is changing.",
      chatTitle: "Ask about coverage movement",
      chatDescription: "Use the chat to compare narratives, sources, entities, and risks from the stored data.",
      placeholder: "Example: What narratives are growing and which sources are driving them?",
      prompts: [
        "What narratives are growing?",
        "Which portals are driving the story?",
        "Which entities are connected?",
        "What changed since the last period?",
      ],
      actionLabel: "Analyze",
    },
    business_risk: {
      eyebrow: "Business Risk Monitor",
      title: "Screen the counterparty before the decision",
      description: "Ask what has been reported about the companies, officials and regulatory topics on this file, and how far it stands up.",
      chatTitle: "Ask about a screened subject",
      chatDescription: "Ask what has been alleged, who reported it, when, and whether more than one outlet carried it.",
      placeholder: "Example: What has been reported about this company in the last month?",
      prompts: [
        "What has been reported about the subjects on this file?",
        "Which outlets carried it?",
        "Which stories rest on a single outlet?",
        "What changed since the last period?",
      ],
      actionLabel: "Open Screening",
    },
    diaspora: {
      eyebrow: "Diaspora Digest",
      title: "Simple Macedonia briefing",
      description: "Ask plain-language questions about the latest news, key people, and what matters without needing to read every portal.",
      chatTitle: "Ask for a simple explanation",
      chatDescription: "Ask what happened, why it matters, who is involved, and where to read the original coverage.",
      placeholder: "Example: Explain the most important Macedonia news today simply.",
      prompts: [
        "What is important today?",
        "Explain this in simple terms.",
        "Who is involved?",
        "Where can I read more?",
      ],
      actionLabel: "Explain",
    },
  };
  return configs[type] ?? {
    eyebrow: "Client Intelligence Desk",
    title: "Ask about monitored coverage",
    description: "Use the assistant to search this client's permitted news data, citations, sources, and saved history.",
    chatTitle: "Ask NewsIntel",
    chatDescription: "Ask about latest mentions, sources, risks, summaries, and recommended next actions.",
    placeholder: "Example: What is the latest important coverage?",
    prompts: [
      "What is the latest important coverage?",
      "Who is mentioning this client?",
      "What needs attention?",
      "Summarize the source trail.",
    ],
    actionLabel: "Ask",
  };
}

function ClientChatPanel({
  title,
  description,
  placeholder,
  prompts,
  chatQuestion,
  chatAnswer,
  chatStatus,
  onChatQuestionChange,
  onAskChat,
  onNewChat,
}: {
  title: string;
  description: string;
  placeholder: string;
  prompts: string[];
  chatQuestion: string;
  chatAnswer?: ClientChatResponse;
  chatStatus?: string;
  onChatQuestionChange: (question: string) => void;
  onAskChat: (question?: string) => void;
  onNewChat: () => void;
}) {

  return (
    <Panel eyebrow="Ask NewsIntel" title={title} className="span-2 client-chat-panel">
      <div className="client-chat-layout">
        <div className="client-chat-input">
          <div className="client-chat-toolbar">
            <p>{description}</p>
            <button className="text-button" type="button" onClick={onNewChat}>New conversation</button>
          </div>
          <form
            className="client-chat-form"
            onSubmit={(event) => {
              event.preventDefault();
              onAskChat();
            }}
          >
            <textarea
              value={chatQuestion}
              onChange={(event) => onChatQuestionChange(event.target.value)}
              placeholder={placeholder}
              rows={3}
            />
            <button className="primary-button" type="submit">Ask</button>
          </form>
          <div className="tag-row">
            {prompts.map((prompt) => (
              <button className="text-button" type="button" key={prompt} onClick={() => onAskChat(prompt)}>
                {prompt}
              </button>
            ))}
          </div>
          {chatStatus ? <p className="muted">{chatStatus}</p> : null}
        </div>
        <div className="client-chat-answer">
          {chatAnswer ? (
            <div className="stack">
              <div className="card-meta">
                <Pill tone={chatAnswer.confidence.level === "high" ? "green" : chatAnswer.confidence.level === "medium" ? "gold" : "coral"}>
                  {chatAnswer.confidence.level || "unknown"} confidence
                </Pill>
                <Pill>{chatAnswer.confidence.article_count ?? 0} articles</Pill>
                <Pill>{chatAnswer.confidence.source_count ?? 0} sources</Pill>
                <Pill tone={chatAnswer.retrieval?.abstained ? "coral" : "green"}>
                  {chatAnswer.retrieval?.abstained
                    ? "No supported match"
                    : `${chatAnswer.retrieval?.returned_count ?? chatAnswer.confidence.article_count ?? 0} ranked evidence`}
                </Pill>
                <Pill>{chatAnswer.mode.replaceAll("_", " ")}</Pill>
                <Pill tone={chatAnswer.generation?.grounding_validated ? "green" : "gold"}>
                  {chatAnswer.generation?.grounding_validated ? "AI + citations checked" : "Local evidence answer"}
                </Pill>
              </div>
              <div className="client-chat-transcript" aria-label="Conversation history">
                {chatAnswer.history.slice(-8).map((message) => (
                  <div className={`client-chat-message is-${message.role}`} key={message.id}>
                    <span>{message.role === "user" ? "You" : "NewsIntel"}</span>
                    <p>{message.content}</p>
                  </div>
                ))}
              </div>
              <div className="client-chat-summary">
                {chatAnswer.summary.split("\n").slice(0, 4).map((line) => (
                  <p key={line}>{line}</p>
                ))}
              </div>
              {chatAnswer.suggested_actions.length ? (
                <div className="tag-row">
                  {chatAnswer.suggested_actions.map((action) => <Pill tone="gold" key={action}>{action}</Pill>)}
                </div>
              ) : null}
              {chatAnswer.citations.length ? (
                <div className="mini-source-list">
                  {chatAnswer.citations.slice(0, 4).map((item) => (
                    <a className="article-title" href={item.url || undefined} target="_blank" rel="noreferrer" key={item.article_id}>
                      {item.source_name}: {item.claim}
                    </a>
                  ))}
                </div>
              ) : null}
              {chatAnswer.restrictions.length ? (
                <p className="muted">{chatAnswer.restrictions[0]}</p>
              ) : null}
            </div>
          ) : (
            <div className="empty-state">Ask a question to get a sourced answer from this client's saved news database.</div>
          )}
        </div>
      </div>
    </Panel>
  );
}

export function PoliticalFigureWorkspace({
  components,
  dateLabel,
  changes,
  clientDash,
  selectedTab,
  incidents,
  status,
  onSelectTab,
  onResponsePack,
  onTimeline,
  onSaveCase,
  onCreateAlert,
  onInspectArticle,
  chatQuestion,
  chatAnswer,
  chatStatus,
  onChatQuestionChange,
  onAskChat,
  onNewChat,
}: WorkspaceSharedProps & {
  clientDash?: ClientDashboard;
  selectedTab: ClientTab;
  incidents: Incident[];
  status?: string;
  onSelectTab: (tab: ClientTab) => void;
  onResponsePack: (watchlistItemId: number) => void;
  onTimeline: (watchlistItemId: number) => void;
  onSaveCase: (watchlistItemId: number) => void;
  onCreateAlert: (watchlistItemId: number) => void;
  onInspectArticle: (article: Article) => void;
  chatQuestion: string;
  chatAnswer?: ClientChatResponse;
  chatStatus?: string;
  onChatQuestionChange: (question: string) => void;
  onAskChat: (question?: string) => void;
  onNewChat: () => void;
}) {
  const { IncidentCard } = components;

  if (!clientDash) {
    return (
      <Panel eyebrow="Political Figure" title="Select a Figure" className="span-2">
        <div className="empty-state">Choose a political figure client to open their personal monitoring desk.</div>
      </Panel>
    );
  }

  const targetName = clientDash.client.name.replace(/Defense Desk|Demo/gi, "").replace(/\s+/g, " ").trim() || clientDash.client.name;
  const targetRisk = clientDash.risk_items.find((item) => item.item_type === "entity" && item.attack_count > 0)
    || clientDash.risk_items.find((item) => item.attack_count > 0)
    || clientDash.risk_items[0];
  const attackItems = clientDash.risk_items.filter((item) => item.attack_count > 0);
  // Attack language aimed at this client that the product will not put a
  // name to. These used to be dropped: `attack_count` is zero for them,
  // so the panel said "No sourced risk reports in the selected window"
  // while the sentences sat in the database. The finding is real; only
  // the speaker is unestablished, and that is what the card says.
  const unattributedItems = clientDash.risk_items.filter(
    (item) => !item.attack_count && (item.unattributed_attack_count ?? 0) > 0,
  );
  const unattributedCount = unattributedItems.reduce(
    (total, item) => total + (item.unattributed_attack_count ?? 0),
    0,
  );
  const namesAwaitingReview = unattributedItems.reduce(
    (total, item) => total + (item.names_awaiting_review ?? 0),
    0,
  );
  const allAttackDetails = uniqueAttackDetails(attackItems);
  const targetAttackDetails = targetRisk?.attack_details || [];
  const mentionSources = sourceBreakdownFromArticles(clientDash.recent_articles);
  const primaryAttack = targetAttackDetails[0];
  const seriousRisk = targetRisk?.severity === "critical" || targetRisk?.severity === "high";
  const recentMentions = clientDash.recent_articles.slice(0, 3);
  const attackerLabel = primaryAttack?.attacker || "Speaker not yet confirmed";
  const targetLabel = primaryAttack?.target || targetRisk?.label || targetName;
  const matchedArticleCount = clientDash.metrics.matched_articles ?? clientDash.recent_articles.length;
  // The same window a window earlier, so the headline count on this
  // strip says whether it is a quiet week or a bad one.
  const previousArticleCount = clientDash.metrics.previous_matched_articles;
  const mentionDelta =
    typeof matchedArticleCount === "number" && typeof previousArticleCount === "number"
      ? matchedArticleCount - previousArticleCount
      : null;

  const renderMentionRow = (article: Article) => {
    const summary = article.summaries?.find((item) => item.summary_type === "short")?.text
      || article.summaries?.[0]?.text;

    return (
      <article className="figure-mention-row" key={article.id}>
        <div className="figure-mention-copy">
          <div className="figure-mention-meta">
            <span>{article.source_name || article.platform_account_name || "Unknown source"}</span>
            <span>{dateLabel(article.published_at || article.fetched_at || article.ingested_at)}</span>
          </div>
          <strong>{article.title}</strong>
          {summary ? <p>{summary}</p> : null}
        </div>
        <div className="figure-mention-actions">
          <button className="icon-text-button" type="button" onClick={() => onInspectArticle(article)}>
            <BookOpenText size={16} aria-hidden="true" />
            Summary
          </button>
          <a className="icon-text-link" href={article.url} target="_blank" rel="noreferrer">
            <ExternalLink size={15} aria-hidden="true" />
            Source
          </a>
        </div>
      </article>
    );
  };

  return (
    <div className="figure-dashboard-shell">
      <section className="figure-profile-header" aria-label="Political figure workspace">
        <div>
          <p className="eyebrow">Private media intelligence</p>
          <h3>{targetName}</h3>
          <p>Your coverage, verified risks, evidence, and response tools in one focused briefing.</p>
        </div>
        <div className="figure-profile-status">
          <span>Current status</span>
          <strong className={seriousRisk ? "is-urgent" : "is-stable"}>
            {seriousRisk ? "Decision needed" : "No urgent response"}
          </strong>
        </div>
      </section>

      <section className="figure-snapshot-strip" aria-label="Coverage snapshot">
        <div>
          <span>Mentions</span>
          <strong>{matchedArticleCount}</strong>
          {mentionDelta !== null ? (
            <small>
              {mentionDelta > 0
                ? `+${mentionDelta} vs last period`
                : mentionDelta < 0
                  ? `${mentionDelta} vs last period`
                  : "same as last period"}
            </small>
          ) : null}
        </div>
        <div>
          <span>News sources</span>
          <strong>{mentionSources.length}</strong>
        </div>
        <div>
          <span>Sourced risk reports</span>
          <strong>{allAttackDetails.length}</strong>
          {/* The tile counts attributed reports, which is what its label
              says, and a reader scanning tiles stops at the number. A
              zero here over a panel listing two findings is one screen
              giving two answers, so the tile names the other count
              rather than absorbing it. */}
          {unattributedCount ? (
            <small>{unattributedCount} more, speaker not established</small>
          ) : null}
        </div>
        <div>
          <span>Saved cases</span>
          <strong>{incidents.length}</strong>
        </div>
      </section>

      {selectedTab === "briefs" ? (
        <>
          <div className="figure-today-layout">
            <Panel
              eyebrow="Priority now"
              title="What needs your attention"
              className={`figure-focus-panel ${seriousRisk ? "is-urgent" : "is-calm"}`}
              action={<Pill tone={severityTone(targetRisk?.severity)}>{targetRisk?.severity || "stable"}</Pill>}
            >
              {targetRisk && targetRisk.attack_count > 0 ? (
                <div className="figure-decision-brief">
                  <div className="figure-decision-heading">
                    <ShieldAlert size={22} aria-hidden="true" />
                    <div>
                      <span>Main critic identified</span>
                      <strong>{attackerLabel}</strong>
                    </div>
                  </div>
                  <p className="figure-decision-summary">{attackExplanation(targetRisk)}</p>
                  <dl className="figure-decision-facts">
                    <div>
                      <dt>What is the claim about?</dt>
                      <dd>{attackThemes(targetRisk)[0] || "Targeted negative coverage"}</dd>
                    </div>
                    <div>
                      <dt>Who is targeted?</dt>
                      <dd>{targetLabel}</dd>
                    </div>
                    <div>
                      <dt>How far has it spread?</dt>
                      <dd>{new Set(targetAttackDetails.map((detail) => detail.reported_by)).size} portals, {targetRisk.attack_count} flagged reports</dd>
                    </div>
                    <div>
                      <dt>Latest evidence</dt>
                      <dd>{dateLabel(primaryAttack?.published_at || targetRisk.latest_at)}</dd>
                    </div>
                  </dl>
                  {primaryAttack?.allegation || primaryAttack?.quote ? (
                    <blockquote className="figure-claim-preview">
                      <span>Stored allegation</span>
                      <p>{primaryAttack.allegation || primaryAttack.quote}</p>
                    </blockquote>
                  ) : null}
                  <div className="figure-action-row">
                    <button className="primary-button" type="button" onClick={() => onResponsePack(targetRisk.watchlist_item_id)}>
                      Build a sourced response
                    </button>
                    <button className="secondary-button" type="button" onClick={() => onTimeline(targetRisk.watchlist_item_id)}>
                      Open timeline
                    </button>
                    <button className="text-button" type="button" onClick={() => onSelectTab("risks")}>
                      Review all risks
                    </button>
                  </div>
                </div>
              ) : (
                <div className="figure-clear-state">
                  <strong>No supported attack pattern is active.</strong>
                  <p>Continue monitoring recent mentions. A public response is not recommended without a specific, sourced allegation.</p>
                  <button className="text-button" type="button" onClick={() => onSelectTab("reports")}>Review mentions</button>
                </div>
              )}
            </Panel>

            {changes ? <AttackChangePanel report={changes} /> : null}

            <section className="figure-assistant-card" aria-labelledby="figure-assistant-title">
              <div className="figure-assistant-heading">
                <MessageCircleQuestion size={22} aria-hidden="true" />
                <div>
                  <p className="eyebrow">Private research</p>
                  <h3 id="figure-assistant-title">Ask about your coverage</h3>
                </div>
                {chatAnswer ? <button className="text-button" type="button" onClick={onNewChat}>Clear</button> : null}
              </div>
              <p>Ask what happened, who said it, how the story spread, or what evidence supports a response.</p>
              <form
                className="figure-assistant-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  onAskChat();
                }}
              >
                <textarea
                  value={chatQuestion}
                  onChange={(event) => onChatQuestionChange(event.target.value)}
                  placeholder="Ask a question about your coverage..."
                  rows={3}
                  aria-label="Ask about your coverage"
                />
                <button className="primary-button" type="submit">
                  Ask
                  <ArrowRight size={16} aria-hidden="true" />
                </button>
              </form>
              <div className="figure-question-list" aria-label="Suggested questions">
                {[
                  "What is the latest about me?",
                  "Who is criticizing me and why?",
                  "Which portals are spreading this?",
                  "What can I safely say in response?",
                ].map((prompt) => (
                  <button type="button" key={prompt} onClick={() => onAskChat(prompt)}>{prompt}</button>
                ))}
              </div>
              {chatStatus ? <p className="figure-assistant-status">{chatStatus}</p> : null}
              {chatAnswer ? (
                <div className="figure-assistant-answer" aria-live="polite">
                  <div className="card-meta">
                    <Pill tone={chatAnswer.confidence.level === "high" ? "green" : chatAnswer.confidence.level === "medium" ? "gold" : "coral"}>
                      {chatAnswer.confidence.level || "unknown"} confidence
                    </Pill>
                    <Pill>{chatAnswer.confidence.source_count ?? 0} sources</Pill>
                    <Pill tone={chatAnswer.retrieval?.abstained ? "coral" : "green"}>
                      {chatAnswer.retrieval?.abstained
                        ? "No supported match"
                        : `${chatAnswer.retrieval?.returned_count ?? chatAnswer.confidence.article_count ?? 0} ranked evidence`}
                    </Pill>
                  </div>
                  {/* The answer to the question that was asked. This
                      panel used to print chatAnswer.summary and stop
                      there -- the raw "[S1] Telma (2026-10-28): ..."
                      evidence lines -- so a figure who asked who was
                      criticising them got a citation dump and no
                      answer. The evidence belongs under it, where the
                      rest of the product puts it. */}
                  {chatAnswer.answer ? <p className="figure-assistant-reply">{chatAnswer.answer}</p> : null}
                  {chatAnswer.citations.length ? (
                    <details>
                      <summary>View cited evidence ({chatAnswer.citations.length})</summary>
                      <div className="figure-assistant-evidence">
                        {chatAnswer.summary.split("\n").filter(Boolean).slice(0, 5).map((line) => (
                          <p key={line}>{line}</p>
                        ))}
                      </div>
                      <div className="mini-source-list">
                        {chatAnswer.citations.slice(0, 5).map((item) => (
                          <a href={item.url || undefined} target="_blank" rel="noreferrer" key={item.article_id}>
                            {item.source_name}: {item.claim}
                          </a>
                        ))}
                      </div>
                    </details>
                  ) : null}
                  {chatAnswer.restrictions.length ? <small>{chatAnswer.restrictions[0]}</small> : null}
                </div>
              ) : (
                <p className="figure-assistant-note">Answers are limited to information this account is permitted to access and include source citations when evidence exists.</p>
              )}
            </section>
          </div>

          <section className="figure-mentions-section" aria-labelledby="latest-mentions-title">
            <div className="section-title-row">
              <div>
                <p className="eyebrow">Latest coverage</p>
                <h3 id="latest-mentions-title">Latest mentions about you</h3>
                <p>Mentions are shown separately from verified risks.</p>
              </div>
              <button className="secondary-button" type="button" onClick={() => onSelectTab("reports")}>
                See all mentions
              </button>
            </div>
            <div className="figure-mention-list">
              {recentMentions.length ? recentMentions.map(renderMentionRow) : <div className="empty-state">No matched articles in this period.</div>}
            </div>
          </section>
        </>
      ) : null}

      {selectedTab === "reports" ? (
        <Panel eyebrow="Your mentions" title="Everything being said about you">
          <div className="figure-view-intro">
            <p>Browse article summaries first, then open the original portal when you need the full context. A mention is not automatically an attack.</p>
            <div className="figure-source-summary">
              {mentionSources.slice(0, 6).map((source) => (
                <span key={source.name}><strong>{source.name}</strong> {source.count}</span>
              ))}
            </div>
          </div>
          <div className="figure-mention-list is-full">
            {clientDash.recent_articles.length
              ? clientDash.recent_articles.slice(0, 20).map(renderMentionRow)
              : <div className="empty-state">No matched articles in this period.</div>}
          </div>
        </Panel>
      ) : null}

      {selectedTab === "risks" ? (
        <Panel eyebrow="Risk decisions" title="Claims that may need a response">
          <p className="panel-intro">Only sourced items classified as targeted criticism appear here. Review the original wording before publishing any response.</p>
          <div className="figure-risk-list">
            {attackItems.length ? attackItems.map((item) => {
              const lead = item.attack_details?.[0];
              return (
                <article className="figure-attack-card" key={item.watchlist_item_id}>
                  <div>
                    <div className="card-meta">
                      <Pill tone={severityTone(item.severity)}>{item.severity}</Pill>
                      <Pill>{item.attack_count} sourced reports</Pill>
                      <Pill>{item.source_count} {item.source_count === 1 ? "portal" : "portals"}</Pill>
                    </div>
                    {/* The heading used to be the critic's name. Two watchlist
                        items that share one lead report -- a figure and the
                        topic he is tangled in, which is the normal case --
                        then produced two cards headed "Venko Filipce", with
                        the same claim and the same explanation under each,
                        and the only thing telling them apart was a grey
                        "Target:" line below the fold. On screen it read as
                        the same card printed twice. The heading names the
                        tracked item, which is what makes the row distinct;
                        the critic moves to the line that says who said it. */}
                    <h3>{item.label}</h3>
                    <p className="figure-risk-attacker">
                      {lead?.attacker ? `Claimed by ${lead.attacker}` : "Critic not confidently identified"}
                    </p>
                    {lead?.allegation || lead?.quote ? (
                      <strong className="figure-risk-claim">{lead.allegation || lead.quote}</strong>
                    ) : null}
                    {/* Without the guard above, a row with no preserved
                        extract fell back to attackExplanation() here and
                        printed the identical sentence twice, once bold. */}
                    <p>{attackExplanation(item)}</p>
                    <div className="figure-risk-meta">
                      {/* Only worth a line when the lead report aims at
                          something other than the item we track. Repeating
                          the heading here is how the old "Target:" line
                          read on most rows. */}
                      {lead?.target && lead.target !== item.label ? (
                        <span>Aimed at: {lead.target}</span>
                      ) : null}
                      <span>Latest: {dateLabel(lead?.published_at || item.latest_at)}</span>
                      <span>{lead?.confidence_label || "unknown"} confidence</span>
                    </div>
                    {item.attack_details?.length ? (
                      <details className="attack-evidence-disclosure">
                        <summary>Review cited reports ({item.attack_details.length})</summary>
                        <div className="attack-evidence-body">
                          {item.attack_details.slice(0, 5).map((detail) => (
                            <article className="attack-source-item" key={detail.article_id}>
                              <strong>{detail.reported_by}: {detail.title}</strong>
                              <p>{detail.allegation || detail.quote || "No exact allegation extract was preserved."}</p>
                              <div className="card-meta">
                                <Pill>{detail.confidence_label} confidence</Pill>
                                <span>{dateLabel(detail.published_at)}</span>
                              </div>
                              <a href={detail.url} target="_blank" rel="noreferrer">Open original report</a>
                            </article>
                          ))}
                        </div>
                      </details>
                    ) : null}
                  </div>
                  <div className="figure-action-row vertical">
                    <button className="primary-button" type="button" onClick={() => onResponsePack(item.watchlist_item_id)}>
                      Build response
                    </button>
                    <button className="secondary-button" type="button" onClick={() => onTimeline(item.watchlist_item_id)}>
                      Timeline
                    </button>
                    <button className="text-button" type="button" onClick={() => onSaveCase(item.watchlist_item_id)}>
                      Save case
                    </button>
                    <button className="text-button" type="button" onClick={() => onCreateAlert(item.watchlist_item_id)}>
                      Alert me
                    </button>
                  </div>
                </article>
              );
            }) : null}

            {unattributedItems.length ? (
              <div className="figure-risk-unattributed">
                <h3>Aimed at you, speaker not established</h3>
                <p className="panel-intro">
                  An outlet used attack language about {unattributedItems.length === 1 ? "one" : unattributedItems.length} of the
                  things you follow, in the sentences below, and we will not name who said it.
                  {namesAwaitingReview > 0
                    ? ` ${namesAwaitingReview === 1 ? "One name is" : `${namesAwaitingReview} names are`} waiting in the review queue; once approved, these become attributed reports.`
                    : " No name was found in the sentence."}
                </p>
                {unattributedItems.map((item) => (
                  <article className="figure-attack-card" key={`unattributed-${item.watchlist_item_id}`}>
                    <div>
                      <div className="card-meta">
                        <Pill tone={severityTone(item.severity)}>{item.severity}</Pill>
                        <Pill>{item.unattributed_attack_count} unattributed</Pill>
                        <Pill>{item.source_count} {item.source_count === 1 ? "portal" : "portals"}</Pill>
                      </div>
                      <h3>{item.label}</h3>
                      <p className="figure-risk-attacker">Speaker not established</p>
                      {item.unattributed_attacks?.[0]?.allegation ? (
                        <strong className="figure-risk-claim">{item.unattributed_attacks[0].allegation}</strong>
                      ) : null}
                      <details className="attack-evidence-disclosure">
                        <summary>Review cited reports ({item.unattributed_attacks?.length ?? 0})</summary>
                        <div className="attack-evidence-body">
                          {(item.unattributed_attacks || []).slice(0, 5).map((detail) => (
                            <article className="attack-source-item" key={detail.article_id}>
                              <strong>{detail.reported_by}: {detail.title}</strong>
                              <p>{detail.allegation || "No exact extract was preserved."}</p>
                              <div className="card-meta">
                                <span>{dateLabel(detail.published_at)}</span>
                                <span>
                                  {detail.attribution_blocked_by === "awaiting_review"
                                    ? "A candidate name is awaiting review"
                                    : "No speaker named in the sentence"}
                                </span>
                              </div>
                              <a href={detail.url} target="_blank" rel="noreferrer">Open original report</a>
                            </article>
                          ))}
                        </div>
                      </details>
                    </div>
                    <div className="figure-action-row vertical">
                      <button className="secondary-button" type="button" onClick={() => onTimeline(item.watchlist_item_id)}>
                        Timeline
                      </button>
                      <button className="text-button" type="button" onClick={() => onSaveCase(item.watchlist_item_id)}>
                        Save case
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            ) : null}

            {!attackItems.length && !unattributedItems.length ? (
              <div className="empty-state">No sourced risk reports in the selected window.</div>
            ) : null}
            {status ? <div className="empty-state">{status}</div> : null}
          </div>
        </Panel>
      ) : null}

      {selectedTab === "cases" ? (
        <Panel eyebrow="Case files" title="Saved evidence and response history">
          <p className="panel-intro">Keep important allegations, evidence, timelines, and drafted responses together for follow-up.</p>
          <div className="alert-list">
            {incidents.length ? incidents.map((incident) => (
              <IncidentCard incident={incident} key={incident.id} />
            )) : <div className="empty-state">No saved cases yet. Save a risk when it needs continued attention.</div>}
          </div>
        </Panel>
      ) : null}

      {selectedTab === "setup" ? (
        <Panel eyebrow="Monitoring" title="People and topics this desk follows">
          <p className="panel-intro">This area is visible to authorized staff for maintaining the figure's monitoring scope and alerts.</p>
          <div className="tag-row">
            {clientDash.watchlist.map((item) => (
              <button className="text-button" key={item.id} type="button" onClick={() => onCreateAlert(item.id)}>
                {item.label}
              </button>
            ))}
          </div>
        </Panel>
      ) : null}
    </div>
  );
}

export function ClientPersonaWorkspace({
  components,
  dateLabel,
  triage,
  verification,
  clientDash,
  selectedTab,
  incidents,
  savedBriefings,
  savedTopics,
  dailyBrief,
  status,
  chatQuestion,
  chatAnswer,
  chatStatus,
  onChatQuestionChange,
  onAskChat,
  onNewChat,
  onSelectTab,
  onResponsePack,
  onTimeline,
  onSaveCase,
  onCreateAlert,
  onInspectArticle,
  onDemoBriefing,
}: WorkspaceSharedProps & {
  clientDash?: ClientDashboard;
  selectedTab: ClientTab;
  incidents: Incident[];
  savedBriefings: SavedBriefing[];
  savedTopics: SavedTopicWatch[];
  dailyBrief?: ClientDailyBrief;
  status?: string;
  chatQuestion: string;
  chatAnswer?: ClientChatResponse;
  chatStatus?: string;
  onChatQuestionChange: (question: string) => void;
  onAskChat: (question?: string) => void;
  onNewChat: () => void;
  onSelectTab: (tab: ClientTab) => void;
  onResponsePack: (watchlistItemId: number) => void;
  onTimeline: (watchlistItemId: number) => void;
  onSaveCase: (watchlistItemId: number) => void;
  onCreateAlert: (watchlistItemId: number) => void;
  onInspectArticle: (article: Article) => void;
  onDemoBriefing: (topic: string, objective: string, requirements: string) => void;
}) {
  const { RiskCard, IncidentCard } = components;

  if (!clientDash) {
    return (
      <Panel eyebrow="Client Workspace" title="Select a Client" className="span-2">
        <div className="empty-state">Choose a client to open their assistant workspace.</div>
      </Panel>
    );
  }

  const config = personaWorkspaceConfig(clientDash.client);
  const topRisk = clientDash.risk_items[0];
  const sourceBreakdown = sourceBreakdownFromArticles(clientDash.recent_articles);
  const latestArticles = clientDash.recent_articles.slice(0, 6);
  const chatHistory = savedBriefings.filter((item) => item.briefing_type === "client_chat").slice(0, 6);
  const seriousRisk = topRisk?.severity === "critical" || topRisk?.severity === "high";
  const prStrategy = clientDash.client.client_type === "pr_agency"
    ? prAgencyWorkflowStrategy(clientDash, topRisk, sourceBreakdown)
    : null;
  const workflowPlan = personaWorkflowPlan(clientDash, topRisk, sourceBreakdown);
  const workflowActions = [
    () => onAskChat(config.prompts[0]),
    () => onSelectTab("reports"),
    () => onSelectTab(
      clientDash.client.client_type === "diaspora" || clientDash.client.client_type === "journalist"
        ? "cases"
        : "risks",
    ),
  ];

  return (
    <div className="persona-workspace-shell span-2">
      {selectedTab === "briefs" ? <>
        {triage ? <AgencyDeskPanel triage={triage} /> : null}
        {verification ? <VerificationDeskPanel desk={verification} /> : null}
        <Panel
        eyebrow={config.eyebrow}
        title={config.title}
        className="persona-focus-panel"
        action={<Pill tone={severityTone(topRisk?.severity)}>{topRisk ? topRisk.severity : "stable"}</Pill>}
      >
        <div className="persona-focus-grid">
          <article className="persona-main-card">
            <span>Today's job</span>
            <strong>{config.description}</strong>
            <p>
              This workspace is scoped to {clientDash.client.name}. It uses stored articles, summaries,
              entities, watchlist matches, citations, and saved chat history.
            </p>
          </article>
          {/* This tile carried a per-persona label -- "Research leads",
              "Press prep", "Client issues", "Exposure" -- over one number:
              the count of articles matching the watchlist. A journalist
              was told they had 9 research leads when they had 9 articles,
              and the strip directly above already said "Articles 9". The
              number names itself now; the persona's voice is in the
              eyebrow, the title and the workflow beside it. */}
          <article className="persona-metric-card">
            <span>Matched articles</span>
            <strong>{clientDash.metrics.matched_articles}</strong>
            <p>{clientDash.watchlist.length} tracked interests, {sourceBreakdown.length} sources, {incidents.length} saved cases.</p>
          </article>
          <article className="persona-metric-card">
            <span>Priority</span>
            <strong>{topRisk?.label || "No urgent item"}</strong>
            <p>{topRisk?.recommended_action || "Keep monitoring latest coverage and source spread."}</p>
          </article>
        </div>
        </Panel>

        <ClientChatPanel
          title={config.chatTitle}
          description={config.chatDescription}
          placeholder={config.placeholder}
          prompts={config.prompts}
          chatQuestion={chatQuestion}
          chatAnswer={chatAnswer}
          chatStatus={chatStatus}
          onChatQuestionChange={onChatQuestionChange}
          onAskChat={onAskChat}
          onNewChat={onNewChat}
        />
      </> : null}

      {selectedTab === "briefs" ? (
        <>
          <Panel eyebrow="Workflow" title={workflowPlan.title} className="span-2">
            <div className="persona-action-grid">
              {workflowPlan.cards.map((card, index) => (
                <button
                  className="persona-action-card"
                  type="button"
                  onClick={workflowActions[index]}
                  key={`${workflowPlan.title}-${card.label}`}
                >
                  <Pill tone="green">{card.label}</Pill>
                  <strong>{card.title}</strong>
                  <span>{card.detail}</span>
                  <span className="persona-action-link">
                    {index === 0 ? config.actionLabel : index === 1 ? "Open source trail" : "Open workspace"}
                  </span>
                </button>
              ))}
            </div>
          </Panel>

          {clientDash.client.client_type === "political_party" ? (
            <Panel eyebrow="Press Conference Prep" title="Fast party briefing starters" className="span-2">
              <div className="persona-action-grid">
                <button className="persona-action-card" type="button" onClick={() => onDemoBriefing("EU path and constitutional changes", "Prepare a sourced party position on the EU path", "Use stored sources only; mark legal and constitutional claims for review")}>
                  <strong>EU path brief</strong>
                  <span>Generate sourced talking points and verification warnings.</span>
                </button>
                <button className="persona-action-card" type="button" onClick={() => onDemoBriefing("Judiciary and corruption", "Prepare a rule-of-law press conference frame", "Separate allegations from official proceedings and avoid unsupported accusations")}>
                  <strong>Rule-of-law brief</strong>
                  <span>Prepare careful language around allegations and institutions.</span>
                </button>
                <button className="persona-action-card" type="button" onClick={() => onDemoBriefing("Economy and living costs", "Prepare a public-facing message on economic pressure", "Use dates, sources, and avoid claims beyond stored evidence")}>
                  <strong>Economy brief</strong>
                  <span>Build a simple public-facing frame from stored coverage.</span>
                </button>
              </div>
            </Panel>
          ) : null}

          {prStrategy ? (
            <Panel
              eyebrow="Client Response Strategy"
              title={prStrategy.publicPosture}
              className="span-2 response-strategy-panel"
              action={<Pill tone={severityTone(topRisk?.severity)}>{topRisk?.severity || "stable"}</Pill>}
            >
              <div className="response-summary-grid">
                <article>
                  <span>Primary client line</span>
                  <strong>{prStrategy.primaryLine}</strong>
                  <p>{prStrategy.messageAngle}</p>
                </article>
                <article>
                  <span>Send gate</span>
                  <strong>{prStrategy.publicationGate}</strong>
                  <p>Use this as an account-manager update. Open a response pack before drafting public copy.</p>
                </article>
              </div>
              {prStrategy.evidence.length ? (
                <div className="strategy-block">
                  <strong>Evidence to attach</strong>
                  <div className="mini-source-list">
                    {prStrategy.evidence.map((item) => (
                      <a href={item.url} target="_blank" rel="noreferrer" key={`${item.source}-${item.title}`}>
                        {item.source}: {item.title}
                      </a>
                    ))}
                  </div>
                </div>
              ) : null}
              <div className="persona-two-column">
                <div className="strategy-block">
                  <strong>Do not overclaim</strong>
                  <ul className="response-list">
                    {prStrategy.claimsToAvoid.map((item) => <li key={item}>{item}</li>)}
                  </ul>
                </div>
                <div className="strategy-block">
                  <strong>Before sending</strong>
                  <ul className="response-list">
                    {prStrategy.questions.map((item) => <li key={item}>{item}</li>)}
                  </ul>
                </div>
              </div>
              <div className="tag-row">
                {prStrategy.notes.map((item) => <Pill tone="gold" key={item}>{item}</Pill>)}
              </div>
            </Panel>
          ) : null}

          {dailyBrief?.digest ? (
            <ReaderDigestPanel digest={dailyBrief.digest} />
          ) : (
          // The brief is always one day, whatever the coverage window
          // above says. Unlabelled, its "3 tracked subjects had no
          // coverage in this window" read as a contradiction of the
          // desk beside it, which had just listed four with coverage
          // over thirty days.
          <Panel
            eyebrow={
              dailyBrief
                ? `Latest coverage · last ${dailyBrief.period_days} ${dailyBrief.period_days === 1 ? "day" : "days"}`
                : "Latest coverage"
            }
            title={dailyBrief?.headline || "What changed recently"}
            className="span-2"
          >
            <div className="persona-two-column">
              <div className="stack">
                <p>{dailyBrief?.summary || "Ask the assistant or review the latest matched articles for this client."}</p>
                <Recommendations
                  items={(dailyBrief?.recommended_actions ?? ["Ask a question to create a sourced client update."]).slice(0, 4)}
                />
              </div>
              <div className="mini-source-list">
                {latestArticles.length ? latestArticles.slice(0, 4).map((article) => (
                  <button className="text-button subtle-link" type="button" key={article.id} title={`${article.source_name}: ${article.title}`} onClick={() => onInspectArticle(article)}>
                    {article.source_name}: {article.title}
                  </button>
                )) : <div className="empty-state">No matched articles yet.</div>}
              </div>
            </div>
          </Panel>
          )}
        </>
      ) : null}

      {selectedTab === "risks" ? (
        <Panel
          eyebrow={clientDash.client.client_type === "diaspora" ? "Important" : "Signals"}
          title={
            clientDash.client.client_type === "diaspora"
              ? "Developments worth a second look"
              : "Items needing attention"
          }
          className="span-2"
        >
          <div className="figure-risk-list">
            {clientDash.risk_items.length ? clientDash.risk_items.map((item) => (
              <RiskCard
                item={item}
                key={item.watchlist_item_id}
                researchMode={
                  clientDash.client.client_type === "journalist"
                  || clientDash.client.client_type === "media_analyst"
                }
                readerMode={clientDash.client.client_type === "diaspora"}
                onResponsePack={onResponsePack}
                onTimeline={onTimeline}
                onSaveCase={onSaveCase}
                onCreateAlert={onCreateAlert}
              />
            )) : <div className="empty-state">No risk signals in this period.</div>}
            {status ? <div className="empty-state">{status}</div> : null}
          </div>
        </Panel>
      ) : null}

      {selectedTab === "reports" ? (
        <>
          <Panel eyebrow="Source Trail" title="Where this client appears" className="span-2">
            <div className="portal-grid">
              {sourceBreakdown.length ? sourceBreakdown.map((source) => (
                <article className="portal-card" key={source.name}>
                  <div>
                    <span>{source.name}</span>
                    <strong>{source.count}</strong>
                    <p>Latest: {dateLabel(source.latest)}</p>
                  </div>
                  <div className="mini-source-list">
                    {source.samples.map((article) => (
                      <button className="text-button subtle-link" type="button" key={article.id} title={article.title} onClick={() => onInspectArticle(article)}>
                        {article.title}
                      </button>
                    ))}
                  </div>
                </article>
              )) : <div className="empty-state">No source spread yet.</div>}
            </div>
          </Panel>
          <Panel eyebrow="Saved Outputs" title="Chat history and saved work" className="span-2">
            <div className="source-list">
              {chatHistory.length ? chatHistory.map((item) => (
                <article className="source-card" key={item.id}>
                  <div className="source-main">
                    <div>
                      <div className="card-meta">
                        <Pill>{item.briefing_type.replaceAll("_", " ")}</Pill>
                        <Pill tone="gold">{dateLabel(item.created_at)}</Pill>
                      </div>
                      <strong>{item.title}</strong>
                      <p>{String(item.payload?.answer || item.notes || "").slice(0, 220)}</p>
                    </div>
                    <strong>#{item.id}</strong>
                  </div>
                </article>
              )) : <div className="empty-state">No saved chat answers yet. Ask a question to create the first one.</div>}
            </div>
          </Panel>
        </>
      ) : null}

      {selectedTab === "cases" ? (
        <Panel eyebrow="Saved Work" title="Cases and watched topics" className="span-2">
          <div className="persona-two-column">
            <div className="alert-list">
              {incidents.length ? incidents.map((incident) => (
                <IncidentCard incident={incident} key={incident.id} />
              )) : <div className="empty-state">No saved case files yet.</div>}
            </div>
            <div className="source-list">
              {savedTopics.length ? savedTopics.slice(0, 6).map((topic) => (
                <article className="source-card" key={topic.watchlist_item.id}>
                  <div className="source-main">
                    <div>
                      <div className="card-meta">
                        <Pill>{topic.article_count} articles</Pill>
                        <Pill>{topic.source_count} sources</Pill>
                      </div>
                      <strong>{topic.watchlist_item.label}</strong>
                      <p>{topic.recommended_action}</p>
                    </div>
                  </div>
                </article>
              )) : <div className="empty-state">No saved topic watches yet.</div>}
            </div>
          </div>
        </Panel>
      ) : null}

      {selectedTab === "setup" ? (
        <Panel eyebrow="Watchlist" title="What this workspace can see" className="span-2">
          <div className="tag-row">
            {clientDash.watchlist.map((item) => (
              <button className="text-button" key={item.id} type="button" onClick={() => onCreateAlert(item.id)}>
                {item.label}
              </button>
            ))}
          </div>
        </Panel>
      ) : null}
    </div>
  );
}


