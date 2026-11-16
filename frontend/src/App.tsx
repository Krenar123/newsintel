import { useCallback, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AdminLegalLibrary } from "./adminLegal";
import { AdminUsers } from "./adminUsers";
import { AdminFacebookPages } from "./adminFacebook";
import * as clientRisk from "./clientRiskActions";
import * as ops from "./opsActions";
import { AdminAttackReview } from "./adminAttackReview";
import {
  OperationsFreshnessPanel,
  WarRoomOpsCommand,
  WarRoomSourceHealth,
  WarRoomWatchlistRisks,
} from "./opsPanels";
import {
  WarRoomExecutiveBrief,
  WarRoomGateChecks,
  WarRoomIntelligenceQA,
  WarRoomMorningBrief,
  WarRoomReliability,
  WarRoomRunbook,
  WarRoomSchedulerStatus,
  WarRoomSpreadRadar,
  WarRoomTopStories,
} from "./warRoomPanels";
import { AdminBackups, AdminLiveOps, AdminSchedulerControl } from "./adminPipeline";
import {
  AdminArticleAudit,
  AdminBriefReadiness,
  AdminFixQueue,
  AdminIngestionTimeline,
  AdminLaunchChecklist,
  AdminSearchIndexNotes,
  AdminSearchQuality,
  PostIngestionCleanupPanel,
} from "./adminOpsPanels";
import { AdminEntityReview } from "./adminEntityReview";
import { AdminSourceConfig } from "./adminSourceConfig";
import { updateSourceConfig } from "./sourceActions";
import { reviewEntity } from "./entityActions";
import { useOperationsData } from "./useOperationsData";
import type { View } from "./views";
import { EntityDetailPanel, StoryClusterDetail } from "./detailPanels";
import {
  AlertCard,
  ArticleCard,
  ClientCard,
  EntityRows,
  FacebookPageCard,
  IncidentCard,
  NarrativeCard,
  RiskCard,
  SourceCard,
  TrendCard,
} from "./cards";
import {
  BriefingReadinessPanel,
  EvidenceStandingPanel,
  evidenceStandingLines,
  PartyBriefingStrategyPanel,
  PressConferenceDrafts,
  PressQuestionPanel,
  PressPrepRunway,
  SavedBriefingBoard,
  SavedBriefingDetail,
} from "./briefingPanels";
import {
  AttackTimelineContext,
  GroundingContractPanel,
  PrecedentPanel,
  ResponseDecisionGate,
  ResponseDraftVersionList,
  ResponsePacketSummary,
  ResponseStrategyPanel,
  precedentLabel,
} from "./responsePanels";
import {
  DRAFT_LANGUAGES,
  type DraftLanguage,
  Metric,
  Panel,
  Pill,
  SectionHeading,
  SectionNav,
  contractTone,
  dateLabel,
  claimStatusTone,
  draftBody,
  draftLanguageLabel,
  draftShownLanguage,
  draftTone,
  readinessTone,
} from "./ui";
import {
  Activity,
  ArrowRight,
  Bell,
  BookmarkPlus,
  BookOpenText,
  Brain,
  ChartNoAxesCombined,
  CircleDot,
  FileText,
  Gauge,
  Globe2,
  Newspaper,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
  UsersRound,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { GRID, SERIES, SERIES_MUTED, SERIES_PRIMARY, axisProps, tooltipProps } from "./chartTheme";
import {
  Alert,
  API_BASE,
  Article,
  ArticleQualityAudit,
  AttackReviewQueue,
  AttackTimeline,
  BackupStatus,
  CategoryStat,
  Client,
  ClientChatResponse,
  ClientDashboard,
  ClientDailyBrief,
  ClientInput,
  Entity,
  EntityArticle,
  EntityLexiconCoverage,
  EntityQualityReport,
  EvidenceInput,
  FacebookPageMonitor,
  FacebookPageMonitorInput,
  FacebookFetchResult,
  FacebookStatus,
  GroundingContract,
  Incident,
  IngestionSourceHealth,
  IntelligenceQA,
  LaunchChecklist,
  LegalDocumentInput,
  LegalReviewAssignmentInput,
  LegalReviewInput,
  LegalQuality,
  LiveOpsStatus,
  Narrative,
  OpsFixQueue,
  PartyBriefing,
  Precedent,
  PartyBriefingInput,
  PoliticalRisk,
  ResponseDraft,
  ResponsePack,
  SavedBriefing,
  SavedBriefingInput,
  SavedSearch,
  SearchQuality,
  SavedTopicWatch,
  ScraperPreflight,
  SourceConfigValidation,
  SourceStat,
  SourceDrilldown,
  SourceReliability,
  SourceUpdateInput,
  StoryCluster,
  StorySpread,
  Subscription,
  SubscriptionInput,
  TopicBriefing,
  Trend,
  User,
  UserInput,
  WatchlistItemInput,
  SESSION_EXPIRED_EVENT,
  api,
} from "./api";
import {
  ClientPersonaWorkspace,
  PoliticalFigureWorkspace,
  clientMetricLabels,
  clientTabItems,
  type ClientTab,
  type ClientWorkspaceComponents,
} from "./clientWorkspaces";


const views: Array<{ id: View; label: string; icon: React.ComponentType<{ size?: number }> }> = [
  { id: "overview", label: "Overview", icon: Gauge },
  { id: "demo", label: "War Room", icon: Activity },
  { id: "admin", label: "Admin", icon: Brain },
  { id: "clients", label: "Clients", icon: ShieldCheck },
  { id: "articles", label: "Articles", icon: Newspaper },
  { id: "entities", label: "Entities", icon: UsersRound },
  { id: "sources", label: "Sources", icon: Globe2 },
  { id: "stories", label: "Stories", icon: CircleDot },
  { id: "trends", label: "Trends", icon: ChartNoAxesCombined },
  { id: "alerts", label: "Alerts", icon: Bell },
];

/** The sidebar in named sections rather than one flat run.
 *
 *  An operator saw ten equal rows -- Overview, War Room, Admin,
 *  Clients, Articles, Entities, Sources, Stories, Trends, Alerts --
 *  with nothing to say which belonged together or which they wanted
 *  now. Four short groups turn the list into a map: where the
 *  coverage is, who it is for, and what keeps it running. */
const STAFF_SECTIONS: Array<{ label: string; views: View[] }> = [
  { label: "", views: ["overview"] },
  { label: "Coverage", views: ["articles", "entities", "stories", "trends"] },
  { label: "Clients", views: ["clients", "demo", "alerts"] },
  { label: "Operations", views: ["sources", "admin"] },
];

/** A client has one workspace and it is theirs, so it leads and is
 *  not filed under a heading called "Clients". */
const CLIENT_SECTIONS: Array<{ label: string; views: View[] }> = [
  { label: "", views: ["clients"] },
  { label: "Explore", views: ["articles", "entities", "stories", "trends"] },
  { label: "", views: ["alerts"] },
];

function navSections(user?: User) {
  const allowed = new Set(visibleViews(user).map((item) => item.id));
  const sections = user?.role === "client" ? CLIENT_SECTIONS : STAFF_SECTIONS;
  return sections
    .map((section) => ({
      label: section.label,
      items: section.views
        .filter((id) => allowed.has(id))
        .map((id) => views.find((item) => item.id === id)!)
        .filter(Boolean),
    }))
    .filter((section) => section.items.length);
}

function visibleViews(user?: User) {
  if (!user) return views;
  if (user.role === "admin") return views;
  if (user.role === "analyst") return views.filter((item) => item.id !== "admin");
  return views.filter((item) => ["clients", "articles", "entities", "stories", "trends", "alerts"].includes(item.id));
}

function navLabel(view: View, user?: User) {
  if (user?.role !== "client") return views.find((item) => item.id === view)?.label ?? "Workspace";
  const labels: Partial<Record<View, string>> = {
    clients: "My Dashboard",
    articles: "News",
    entities: "People & Orgs",
    stories: "Story Spread",
    trends: "Trends",
    alerts: "Alerts",
  };
  return labels[view] ?? views.find((item) => item.id === view)?.label ?? "Workspace";
}

// Charts read the same palette the rest of the product does.
const COLORS = SERIES;

function params(input: Record<string, string | number | undefined>) {
  const search = new URLSearchParams();
  Object.entries(input).forEach(([key, value]) => {
    if (value !== undefined && value !== "") search.set(key, String(value));
  });
  return search;
}

function RiskPanel({
  risk,
  title,
  onCreateAlert,
  alertStatus,
}: {
  risk?: PoliticalRisk;
  title: string;
  onCreateAlert?: (suggestion: PoliticalRisk["alert_suggestions"][number]) => void;
  alertStatus?: string;
}) {
  const tone = risk?.level === "critical" || risk?.level === "high"
    ? "coral"
    : risk?.level === "medium"
    ? "gold"
    : "green";
  const breakdown = Object.entries(risk?.breakdown ?? {}).filter(([, value]) => value > 0);
  return (
    <Panel eyebrow="Risk" title={title} action={<Pill tone={tone}>{risk?.level || "loading"}</Pill>}>
      {risk ? (
        <div className="risk-block">
          <div className="risk-score">
            <strong>{risk.score}</strong>
            <span>/100</span>
          </div>
          {breakdown.length ? (
            <div className="risk-breakdown">
              {breakdown.map(([key, value]) => (
                <div className="risk-breakdown-row" key={key}>
                  <div>
                    <span>{key.replaceAll("_", " ")}</span>
                    <b>{value}</b>
                  </div>
                  <div className="risk-bar">
                    <span style={{ width: `${Math.min(100, Math.max(4, value * 4))}%` }} />
                  </div>
                </div>
              ))}
            </div>
          ) : null}
          <div className="stack">
            {risk.drivers.slice(0, 5).map((driver) => (
              <p key={driver}>{driver}</p>
            ))}
          </div>
          {risk.events?.length ? (
            <div className="risk-events">
              <p className="eyebrow">Risk Events</p>
              {risk.events.slice(0, 4).map((event) => (
                <article className="risk-event" key={`${event.event_type}-${event.title}`}>
                  <div className="card-meta">
                    <Pill tone={event.severity === "high" ? "coral" : event.severity === "medium" ? "gold" : "green"}>
                      {event.severity}
                    </Pill>
                    <Pill>{event.event_type.replaceAll("_", " ")}</Pill>
                    {event.source_count ? <Pill>{event.source_count} sources</Pill> : null}
                  </div>
                  <strong>{event.title}</strong>
                  {event.why_it_matters ? <p>{event.why_it_matters}</p> : null}
                  {event.recommended_action ? <p className="muted">{event.recommended_action}</p> : null}
                </article>
              ))}
            </div>
          ) : null}
          {risk.alert_suggestions?.length ? (
            <div className="risk-alerts">
              <p className="eyebrow">Suggested Alerts</p>
              <div className="tag-row">
                {risk.alert_suggestions.map((suggestion) => (
                  <button
                    className="text-button risk-alert-button"
                    type="button"
                    onClick={() => onCreateAlert?.(suggestion)}
                    key={`${suggestion.type}-${suggestion.label}`}
                    disabled={!onCreateAlert}
                  >
                    <Bell size={14} />
                    {suggestion.label}
                  </button>
                ))}
              </div>
              {alertStatus ? <p className="muted">{alertStatus}</p> : null}
            </div>
          ) : null}
          {risk.items.length ? (
            <div className="article-list compact">
              {risk.items.slice(0, 4).map((item) => (
                <a className="text-button" href={item.url} target="_blank" rel="noreferrer" key={item.article_id}>
                  {item.source_name}: {item.title}
                </a>
              ))}
            </div>
          ) : null}
        </div>
      ) : (
        <div className="empty-state">Risk score is loading.</div>
      )}
    </Panel>
  );
}

function CategoryBars({ categories }: { categories: CategoryStat[] }) {
  if (!categories.length) return <div className="empty-state">No category data yet.</div>;

  return (
    <ResponsiveContainer width="100%" height={260}>
      <BarChart data={categories} layout="vertical" margin={{ left: 4, right: 18, top: 4, bottom: 4 }}>
        <CartesianGrid stroke={GRID} horizontal={false} />
        <XAxis type="number" hide />
        <YAxis type="category" dataKey="category" width={82} tick={{ fontSize: 12 }} tickLine={false} axisLine={false} />
        <Tooltip />
        <Bar dataKey="article_count" radius={[0, 8, 8, 0]}>
          {categories.map((_, index) => (
            <Cell key={index} fill={COLORS[index % COLORS.length]} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

function clientTypeLabel(value?: string) {
  if (!value) return "Client";
  return value
    .replaceAll("_", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

type PersonaConfig = {
  title: string;
  mission: string;
  primaryWorkflow: string;
  nextMove: string;
  successSignal: string;
  caution: string;
  workflows: string[];
  paidFeatures: string[];
  setupChecklist: string[];
};

function clientPersonaConfig(client?: Client): PersonaConfig {
  const fallback: PersonaConfig = {
    title: "Client Intelligence Workspace",
    mission: "Track the issues, entities, and sources this client cares about.",
    primaryWorkflow: "Add watchlist items, monitor risk, and turn sourced coverage into briefings or alerts.",
    nextMove: "Open the client dashboard and review the highest-risk watchlist item.",
    successSignal: "Client sees relevant coverage, clear source trails, and one exportable briefing.",
    caution: "Do not present weak single-source coverage as confirmed.",
    workflows: ["Watchlist monitoring", "Risk signals", "Source-backed briefings"],
    paidFeatures: ["Custom watchlists", "Alerts", "PDF exports"],
    setupChecklist: ["Add priority entities or topics", "Create alerts for critical items", "Review recent source coverage"],
  };
  if (!client) return fallback;

  const configs: Record<string, PersonaConfig> = {
    political_party: {
      title: "Party War Room",
      mission: "Help the party prepare sourced positions, press conferences, and rapid responses without overclaiming.",
      primaryWorkflow: "Start from a topic, generate a fact-grounded briefing, verify claims, export the PDF, then copy talking points.",
      nextMove: "Generate a party briefing for the press-conference topic and review claim support.",
      successSignal: "The team has an opening line, evidence bullets, Q&A prep, and do-not-say warnings.",
      caution: "Legal and corruption claims stay as review notes unless official sources support them.",
      workflows: ["Press conference briefing", "Opponent/topic monitoring", "Narrative and source spread", "Evidence-first response packs"],
      paidFeatures: ["Campaign war room", "Daily briefings", "Response assistant", "PDF exports", "Advanced alerts"],
      setupChecklist: ["Add party/opponent names", "Add campaign topics", "Create alerts for attack themes", "Keep legal references reviewed"],
    },
    political_figure: {
      title: "Political Figure Defense Desk",
      mission: "Protect a public figure by showing mentions, attacks, source trails, and safe response options.",
      primaryWorkflow: "Monitor mentions, open response packs for negative stories, save cases, preserve evidence, and export legal-review dossiers.",
      nextMove: "Open the strongest negative mention and generate a response pack before replying.",
      successSignal: "The figure sees what was said, who reported it, whether it spread, and how to answer safely.",
      caution: "Avoid personal counterattacks and preserve evidence before escalating.",
      workflows: ["Mention monitoring", "Attack timeline", "Response pack", "Evidence archive", "Case PDF"],
      paidFeatures: ["Political defense", "Response assistant", "Evidence archive", "In-app alerts", "Incident PDFs"],
      setupChecklist: ["Add official name variants", "Add opponents and attack keywords", "Create mention alerts", "Save serious cases"],
    },
    pr_agency: {
      title: "PR Agency Client Desk",
      mission: "Let an agency manage multiple reputational accounts and produce sourced reporting for clients.",
      primaryWorkflow: "Create one client per account, configure watchlists, monitor source spread, and export client-ready updates.",
      nextMove: "Review client readiness and export the most urgent sourced update.",
      successSignal: "Every account has watchlists, alerts, and a clear client-ready summary.",
      caution: "Keep agency reports source-backed and separate speculation from verified coverage.",
      workflows: ["Multi-client dashboards", "Source intelligence", "Sentiment shifts", "PDF exports"],
      paidFeatures: ["Multiple clients", "White-label reports", "Advanced alerts", "Source reliability context"],
      setupChecklist: ["Create client personas", "Add brand/person keywords", "Set alert thresholds", "Schedule daily reporting"],
    },
    journalist: {
      title: "Journalist Research Desk",
      mission: "Help journalists find story spread, source trails, timelines, and connected entities quickly.",
      primaryWorkflow: "Use search, story clusters, entity profiles, and source trails to build a reporting map.",
      nextMove: "Search the topic, inspect story spread, then open the key entity dossier.",
      successSignal: "The reporter can see timeline, source attribution, related entities, and single-source risks.",
      caution: "Treat platform summaries as research navigation, not as publishable copy.",
      workflows: ["Cross-source validation", "Entity dossiers", "Timeline research", "Source comparison"],
      paidFeatures: ["Research workspace", "Source attribution", "Knowledge graph", "Archive exports"],
      setupChecklist: ["Add beats/topics", "Track institutions", "Review single-source stories", "Follow entity connections"],
    },
    media_analyst: {
      title: "Media Analyst Console",
      mission: "Turn Macedonian media flow into trends, narratives, trust signals, and executive summaries.",
      primaryWorkflow: "Review daily brief, trend shifts, story clusters, and source health, then export analysis.",
      nextMove: "Compare trend shifts with story clusters and source reliability.",
      successSignal: "The analyst can explain what changed, where it spread, and which sources carried it.",
      caution: "Do not over-read sentiment until noisy entities and weak sources are reviewed.",
      workflows: ["Trend monitoring", "Narrative mapping", "Source reliability", "Daily digest"],
      paidFeatures: ["Narrative analytics", "Trend exports", "Source intelligence", "Briefing PDFs"],
      setupChecklist: ["Define topics", "Approve noisy entities", "Watch source health", "Review daily digest"],
    },
    business_risk: {
      title: "Business Risk Monitor",
      mission: "Track political, regulatory, corruption, and reputational signals that can affect companies or deals.",
      primaryWorkflow: "Monitor companies, institutions, officials, and regulatory topics, then create due-diligence briefs.",
      nextMove: "Open risk scoring and export evidence for the highest-risk company or institution.",
      successSignal: "Decision makers see source-backed risk drivers, dates, and citation trails.",
      caution: "Do not treat media allegations as proven legal or financial facts.",
      workflows: ["Entity monitoring", "Regulatory topics", "Risk score", "Evidence exports"],
      paidFeatures: ["Political risk scoring", "Due-diligence packs", "Advanced alerts", "PDF exports"],
      setupChecklist: ["Add target companies", "Add regulators/institutions", "Track corruption/legal topics", "Export evidence packs"],
    },
    diaspora: {
      title: "Diaspora Digest",
      mission: "Give people outside Macedonia a clear, sourced digest of what matters without needing to follow every portal.",
      primaryWorkflow: "Review the daily brief, top stories, trending entities, and explainers in the preferred language.",
      nextMove: "Open the daily brief and save topics for the next digest.",
      successSignal: "Reader gets a clear, sourced snapshot without needing to follow every portal.",
      caution: "Avoid jargon and keep links to original sources visible.",
      workflows: ["Daily digest", "Top stories", "Entity explainers", "Source links"],
      paidFeatures: ["Email digest", "Language preference", "Saved topics", "Brief PDFs"],
      setupChecklist: ["Pick language", "Add hometown/topics", "Track institutions", "Send daily digest"],
    },
  };
  return configs[client.client_type] ?? fallback;
}

function PersonaSwitcher({
  clients,
  activeClientId,
  onSelect,
}: {
  clients: Client[];
  activeClientId?: number;
  onSelect: (id: number) => void;
}) {
  const priority = ["political_party", "political_figure", "media_analyst", "journalist", "pr_agency", "business_risk", "diaspora"];
  const demoClients = [...clients].sort((left, right) => {
    const leftRank = priority.indexOf(left.client_type);
    const rightRank = priority.indexOf(right.client_type);
    return (leftRank === -1 ? 99 : leftRank) - (rightRank === -1 ? 99 : rightRank);
  });
  if (!demoClients.length) return null;

  return (
    <section className="persona-switcher" aria-label="Role dashboards">
      {demoClients.slice(0, 7).map((client) => {
        const config = clientPersonaConfig(client);
        const selected = activeClientId === client.id;
        return (
          <button
            className={`persona-tile ${selected ? "is-active" : ""}`}
            key={client.id}
            type="button"
            onClick={() => onSelect(client.id)}
          >
            <span>{clientTypeLabel(client.client_type)}</span>
            <strong>{config.title}</strong>
            <p>{config.nextMove}</p>
          </button>
        );
      })}
    </section>
  );
}

function PilotReadinessRibbon({
  scheduler,
  sourceHealth,
  articleQuality,
  intelligenceQA,
}: {
  scheduler?: import("./api").SchedulerStatus;
  sourceHealth?: IngestionSourceHealth;
  articleQuality?: ArticleQualityAudit;
  intelligenceQA?: IntelligenceQA;
}) {
  const items = [
    {
      label: "Freshness",
      value: scheduler?.stale_warning ? "Needs attention" : scheduler ? "Fresh enough" : "Checking",
      tone: scheduler?.stale_warning ? "coral" : scheduler ? "green" : "gold",
      detail: scheduler?.stale_minutes !== null && scheduler?.stale_minutes !== undefined
        ? `${scheduler.stale_minutes} min since run`
        : "Scheduler not measured yet",
    },
    {
      label: "Sources",
      value: sourceHealth?.summary ? `${sourceHealth.summary.healthy_count} healthy` : "Checking",
      tone: sourceHealth?.summary?.attention_count ? "gold" : sourceHealth?.summary ? "green" : "gold",
      detail: sourceHealth?.summary ? `${sourceHealth.summary.attention_count} need attention` : "Source health loading",
    },
    {
      label: "Article Quality",
      value: articleQuality ? `${articleQuality.issue_count} flags` : "Checking",
      tone: articleQuality?.issue_count ? "gold" : articleQuality ? "green" : "gold",
      detail: articleQuality ? "Review before client exports" : "Quality audit loading",
    },
    {
      label: "Demo QA",
      value: intelligenceQA ? `${intelligenceQA.score}/100` : "Checking",
      tone: (intelligenceQA?.score ?? 0) >= 80 ? "green" : "gold",
      detail: intelligenceQA?.status?.replaceAll("_", " ") || "Readiness score loading",
    },
  ];

  return (
    <section className="readiness-ribbon" aria-label="Pilot readiness">
      {items.map((item) => (
        <article className="readiness-item" key={item.label}>
          <Pill tone={item.tone}>{item.label}</Pill>
          <strong>{item.value}</strong>
          <span>{item.detail}</span>
        </article>
      ))}
    </section>
  );
}

function PersonaPanel({ client }: { client?: Client }) {
  const config = clientPersonaConfig(client);
  return (
    <Panel eyebrow="Persona Mode" title={config.title} className="span-2">
      <div className="stack">
        <p>{config.mission}</p>
        <div className="brief-grid">
          <article className="brief-item">
            <ShieldCheck size={20} />
            <strong>Primary workflow</strong>
            <p>{config.primaryWorkflow}</p>
          </article>
          <article className="brief-item">
            <Activity size={20} />
            <strong>What to show in demos</strong>
            <p>{config.workflows.slice(0, 3).join(", ")}</p>
          </article>
          <article className="brief-item">
            <Bell size={20} />
            <strong>Billable value</strong>
            <p>{config.paidFeatures.slice(0, 3).join(", ")}</p>
          </article>
        </div>
        <div className="tag-row">
          {config.workflows.map((item) => <Pill tone="gold" key={item}>{item}</Pill>)}
        </div>
        <div className="tag-row">
          {config.setupChecklist.map((item) => <Pill key={item}>{item}</Pill>)}
        </div>
      </div>
    </Panel>
  );
}


/** Who is being talked about, and whether that is new.
 *
 *  The trends page was a grid of cards with a number in a box, which
 *  is the one screen in this product that should be read at a glance
 *  and was the slowest. The data is mentions now against mentions in
 *  the period before, per entity -- a before-and-after per item, not
 *  a time series -- so the right form is magnitude with the earlier
 *  figure marked on it, rather than a line through points that do
 *  not exist.
 *
 *  One hue: length does the comparing. The previous period is a
 *  muted bar behind the current one, so "new" reads as a bar with
 *  nothing behind it and "steady" as two bars the same length. */
/** Whether the viewport is phone-width.
 *
 *  A chart cannot be made responsive with CSS alone: the axis width
 *  is a number the library needs up front, and a 150px label column
 *  on a 375px screen leaves the bars barely a third of the width. */
function useNarrowViewport(breakpoint = 719) {
  const [narrow, setNarrow] = useState(
    () => typeof window !== "undefined" && window.innerWidth <= breakpoint,
  );
  useEffect(() => {
    const query = window.matchMedia(`(max-width: ${breakpoint}px)`);
    const update = () => setNarrow(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, [breakpoint]);
  return narrow;
}

function TrendMovementChart({ trends }: { trends: Trend[] }) {
  const narrow = useNarrowViewport();
  const nameLimit = narrow ? 15 : 26;
  const data = [...trends]
    .sort((left, right) => right.recent_mentions - left.recent_mentions)
    .slice(0, 10)
    .map((trend) => ({
      name: trend.name.length > nameLimit
        ? `${trend.name.slice(0, nameLimit - 1)}\u2026`
        : trend.name,
      now: trend.recent_mentions,
      before: trend.previous_mentions,
    }));

  if (data.length < 2) return null;

  return (
    <Panel
      eyebrow="Momentum"
      title="Mentions this period against the one before"
      className="span-2"
    >
      <div style={{ height: Math.max(220, data.length * 38 + 48) }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} layout="vertical" barGap={2}
                    margin={{ top: 4, right: narrow ? 28 : 36, bottom: 4, left: 4 }}>
            <CartesianGrid stroke={GRID} vertical horizontal={false} />
            <XAxis type="number" allowDecimals={false} {...axisProps} />
            <YAxis type="category" dataKey="name" width={narrow ? 96 : 150}
                   {...axisProps} />
            <Tooltip {...tooltipProps} />
            <Bar dataKey="before" name="Previous period" fill={SERIES_MUTED}
                 radius={[0, 3, 3, 0]} maxBarSize={9} />
            <Bar dataKey="now" name="This period" fill={SERIES_PRIMARY}
                 radius={[0, 3, 3, 0]} maxBarSize={14}>
              <LabelList dataKey="now" position="right"
                         style={{ fill: "#5b615a", fontSize: 12 }} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="chart-key">
        <span><i style={{ background: SERIES_PRIMARY }} />This period</span>
        <span><i style={{ background: SERIES_MUTED }} />Period before</span>
      </div>
    </Panel>
  );
}

const ADMIN_SECTIONS = ["Today's work", "Ingestion", "Data quality", "Platform"];

function workspaceModeConfig(user: User, client?: Client) {
  if (user.role === "admin") {
    return {
      eyebrow: "Admin Operations",
      title: "Platform Control Room",
      detail: "Source health, scheduler freshness, data quality, clients, backups, and launch readiness.",
      tags: ["Fix queue", "Source validation", "Scheduler", "Backups"],
      // These name the parts of the page, they do not report trouble.
      tone: "neutral",
      nextMove: "Clear P0 fix-queue items, confirm scheduler freshness, then run smoke before a demo.",
      successSignal: "Sources are healthy, backups exist, legal/search quality is visible, and smoke is green.",
      caution: "Do not start a pilot without fresh ingestion, backups, and clean source validation.",
    };
  }
  if (user.role === "analyst") {
    return {
      eyebrow: "Analyst Workspace",
      title: "Research and Source Intelligence",
      detail: "Search topics, compare source spread, inspect entities, and prepare sourced analysis.",
      tags: ["Search", "Stories", "Entities", "Trends"],
      tone: "gold",
      nextMove: "Start with topic search, then compare story spread and entity dossiers.",
      successSignal: "Analysis has dates, sources, citations, and clear single-source warnings.",
      caution: "Do not treat summaries as facts without opening the original source trail.",
    };
  }
  const persona = clientPersonaConfig(client);
  return {
    eyebrow: client?.client_type?.replaceAll("_", " ") || "Client Workspace",
    title: persona.title,
    detail: persona.primaryWorkflow,
    tags: persona.workflows.slice(0, 4),
    tone: "green",
    nextMove: persona.nextMove,
    successSignal: persona.successSignal,
    caution: persona.caution,
  };
}

function WorkspaceModeStrip({ user, client }: { user: User; client?: Client }) {
  const mode = workspaceModeConfig(user, client);
  return (
    <section className="mode-strip">
      <div>
        <p className="eyebrow">{mode.eyebrow}</p>
        <strong>{mode.title}</strong>
        <p>{mode.detail}</p>
      </div>
      <div className="tag-row">
        {mode.tags.map((tag) => (
          <Pill tone={mode.tone} key={tag}>{tag}</Pill>
        ))}
      </div>
      <div className="mode-cues">
        <article>
          <span>Next move</span>
          <strong>{mode.nextMove}</strong>
        </article>
        <article>
          <span>Success signal</span>
          <strong>{mode.successSignal}</strong>
        </article>
        <article>
          <span>Caution</span>
          <strong>{mode.caution}</strong>
        </article>
      </div>
    </section>
  );
}

function PersonaCommandCenter({
  clientDash,
  dailyBrief,
  topicBriefing,
  sourceHealth,
  articleQuality,
  onDemoBriefing,
  onResponsePack,
  onTimeline,
  onSaveCase,
}: {
  clientDash?: ClientDashboard;
  dailyBrief?: ClientDailyBrief;
  topicBriefing?: TopicBriefing;
  sourceHealth?: IngestionSourceHealth;
  articleQuality?: ArticleQualityAudit;
  onDemoBriefing: (topic: string, objective: string, requirements: string) => void;
  onResponsePack: (watchlistItemId: number) => void;
  onTimeline: (watchlistItemId: number) => void;
  onSaveCase: (watchlistItemId: number) => void;
}) {
  const client = clientDash?.client;
  if (!client) {
    return (
      <Panel eyebrow="Dashboard Mode" title="Select a Client" className="span-2">
        <div className="empty-state">Choose a client persona to show the right operating dashboard.</div>
      </Panel>
    );
  }

  if (client.client_type === "political_party") {
    return (
      <Panel eyebrow="Party Dashboard" title="Press Conference Command Center" className="span-2">
        <div className="stack">
          <p>Start from a topic, check source spread, then create a factual briefing with claims to verify before anyone speaks publicly.</p>
          <div className="brief-grid">
            <article className="brief-item">
              <FileText size={20} />
              <strong>{dailyBrief?.evidence_brief.length ?? 0} evidence bullets</strong>
              <p>{dailyBrief?.evidence_brief[0]?.claim || "Generate a daily brief or enter a topic to build evidence."}</p>
            </article>
            <article className="brief-item">
              <CircleDot size={20} />
              <strong>{topicBriefing?.validation_status?.replaceAll("_", " ") || "topic validation"}</strong>
              <p>{topicBriefing?.headline || "Use global search to see if a topic is single-source or widely reported."}</p>
            </article>
            <article className="brief-item">
              <Bell size={20} />
              <strong>{clientDash.risk_items.length} response items</strong>
              <p>{clientDash.risk_items[0]?.recommended_action || "No urgent response item for this party."}</p>
            </article>
          </div>
          <div className="tag-row">
            <button className="text-button" type="button" onClick={() => onDemoBriefing("EU path and constitutional changes", "Prepare a sourced party position on the EU path", "Use stored sources only; mark legal and constitutional claims for review")}>
              EU Path Brief
            </button>
            <button className="text-button" type="button" onClick={() => onDemoBriefing("Judiciary and corruption", "Prepare a rule-of-law press conference frame", "Separate allegations from official proceedings and avoid unsupported accusations")}>
              Judiciary Brief
            </button>
            <button className="text-button" type="button" onClick={() => onDemoBriefing("Economy and living costs", "Prepare a public-facing message on economic pressure", "Use dates, sources, and avoid claims beyond stored evidence")}>
              Economy Brief
            </button>
          </div>
        </div>
      </Panel>
    );
  }

  if (client.client_type === "political_figure") {
    const targetName = client.name.replace(/Defense Desk/i, "").trim() || client.name;
    const topRisk = clientDash.risk_items[0];
    const attackCount = clientDash.risk_items.reduce((sum, item) => sum + item.attack_count, 0);
    const sourceCount = topRisk?.source_count ?? 0;
    return (
      <Panel eyebrow="Personal Defense Dashboard" title={`What is being said about ${targetName}?`} className="span-2 figure-command">
        <div className="figure-hero">
          <div>
            <p>
              This dashboard is personalized to the logged-in political figure. It watches their name,
              aliases, opponents, and attack-language themes across stored Macedonian news coverage.
            </p>
            <div className="tag-row">
              <Pill tone={topRisk?.severity === "critical" || topRisk?.severity === "high" ? "coral" : "green"}>
                {topRisk ? `${topRisk.severity} risk` : "No active risk"}
              </Pill>
              <Pill>{clientDash.metrics.matched_articles} recent mentions</Pill>
              <Pill>{sourceCount} sources</Pill>
              <Pill tone={attackCount ? "coral" : "green"}>{attackCount} attack signals</Pill>
            </div>
          </div>
          {topRisk ? (
            <div className="figure-action-card">
              <p className="eyebrow">Recommended now</p>
              <strong>{topRisk.recommended_action}</strong>
              <div className="tag-row">
                <button className="primary-button inline-action" type="button" onClick={() => onResponsePack(topRisk.watchlist_item_id)}>
                  Prepare Response
                </button>
                <button className="text-button" type="button" onClick={() => onTimeline(topRisk.watchlist_item_id)}>
                  View Spread
                </button>
                <button className="text-button" type="button" onClick={() => onSaveCase(topRisk.watchlist_item_id)}>
                  Save Case
                </button>
              </div>
            </div>
          ) : null}
        </div>
        <div className="figure-grid">
          <article className="figure-step">
            <UsersRound size={20} />
            <span>Mentions</span>
            <strong>{clientDash.metrics.matched_articles}</strong>
            <p>Articles matching the figure, aliases, or tracked topics in the selected window.</p>
          </article>
          <article className="figure-step">
            <Bell size={20} />
            <span>Attacks</span>
            <strong>{attackCount}</strong>
            <p>Attack-language signals such as scandal, resignation, corruption, or competence claims.</p>
          </article>
          <article className="figure-step">
            <Globe2 size={20} />
            <span>Spread</span>
            <strong>{sourceCount}</strong>
            <p>Sources carrying the strongest current risk item.</p>
          </article>
          <article className="figure-step">
            <BookOpenText size={20} />
            <span>Response</span>
            <strong>{topRisk ? "Ready" : "Monitor"}</strong>
            <p>Open a response pack before publishing a rebuttal or correction request.</p>
          </article>
        </div>
        <div className="stack">
          <div className="section-title-row">
            <div>
              <p className="eyebrow">Current risks</p>
              <h3>Items needing attention</h3>
            </div>
          </div>
          <div className="stack">
            {clientDash.risk_items.length ? clientDash.risk_items.slice(0, 3).map((item) => (
              <RiskCard
                item={item}
                key={item.watchlist_item_id}
                onResponsePack={onResponsePack}
                onTimeline={onTimeline}
                onSaveCase={onSaveCase}
              />
            )) : <div className="empty-state">No active attack or risk item detected for this figure.</div>}
          </div>
        </div>
      </Panel>
    );
  }

  if (client.client_type === "journalist" || client.client_type === "media_analyst") {
    return (
      <Panel eyebrow={client.client_type === "journalist" ? "Journalist Dashboard" : "Media Analyst Dashboard"} title="Research Desk" className="span-2">
        <div className="stack">
          <p>Use search as the entry point: it supports Macedonian Cyrillic and Latin input, then shows timeline, sources, connected entities, and evidence.</p>
          <div className="brief-grid">
            <article className="brief-item">
              <Search size={20} />
              <strong>{topicBriefing?.article_count ?? 0} topic matches</strong>
              <p>{topicBriefing?.headline || "Search for a person, party, institution, or issue."}</p>
            </article>
            <article className="brief-item">
              <Globe2 size={20} />
              <strong>{topicBriefing?.source_count ?? 0} sources</strong>
              <p>{topicBriefing?.validation_status?.replaceAll("_", " ") || "Source validation appears after search."}</p>
            </article>
            <article className="brief-item">
              <UsersRound size={20} />
              <strong>{topicBriefing?.top_entities.length ?? 0} connected entities</strong>
              <p>{topicBriefing?.top_entities[0]?.name || "Entity connections appear when a topic has matches."}</p>
            </article>
          </div>
          <div className="tag-row">
            {(topicBriefing?.recommended_actions ?? ["Search a topic to build a sourced timeline."]).map((item) => (
              <Pill tone="gold" key={item}>{item}</Pill>
            ))}
          </div>
        </div>
      </Panel>
    );
  }

  return (
    <Panel eyebrow="Dashboard Mode" title="Operational Snapshot" className="span-2">
      <div className="brief-grid">
        <article className="brief-item">
          <ShieldCheck size={20} />
          <strong>{clientDash.watchlist.length} tracked interests</strong>
          <p>Watchlist terms, entities, sources, and topics configured for this client.</p>
        </article>
        <article className="brief-item">
          <Newspaper size={20} />
          <strong>{clientDash.metrics.matched_articles} matches</strong>
          <p>Recent source-backed coverage for the selected client.</p>
        </article>
        <article className="brief-item">
          <Activity size={20} />
          <strong>{sourceHealth?.summary?.healthy_count ?? "-"} healthy sources</strong>
          <p>{articleQuality?.issue_count ?? 0} article quality items currently flagged.</p>
        </article>
      </div>
    </Panel>
  );
}

function DataFreshnessStrip({ status }: { status?: import("./api").SchedulerStatus }) {
  if (!status) return null;
  return (
    <Panel
      eyebrow="Data Freshness"
      title={status.stale_warning ? "Ingestion Needs Attention" : "Ingestion Fresh"}
      action={<Pill tone={status.stale_warning ? "coral" : "green"}>{status.status.replaceAll("_", " ")}</Pill>}
    >
      <div className="tag-row">
        <Pill>Last run {dateLabel(status.last_run_at)}</Pill>
        <Pill>Next expected {dateLabel(status.next_expected_run_at)}</Pill>
        <Pill>{status.interval_minutes} min interval</Pill>
        {status.stale_minutes !== null && status.stale_minutes !== undefined ? (
          <Pill tone={status.stale_warning ? "coral" : "gold"}>{status.stale_minutes} min since run</Pill>
        ) : null}
      </div>
      <p className="muted">{status.stale_warning ? "Start or check the scheduler before relying on latest coverage." : "Freshness looks acceptable for demo and monitoring workflows."}</p>
    </Panel>
  );
}

const dashboardProfiles = [
  {
    label: "Admin",
    title: "Platform Control Room",
    description: "Sources, scheduler, clients, quality, backups, and launch readiness.",
  },
  {
    label: "Party",
    title: "Party War Room",
    description: "Prepare press conferences, talking points, evidence, and Q&A.",
  },
  {
    label: "Political Figure",
    title: "Defense Desk",
    description: "Personalized mentions, attacks, response packs, cases, and evidence trails.",
  },
  {
    label: "PR Agency",
    title: "Client Desk",
    description: "Monitor client reputation, escalations, source spread, and response work.",
  },
  {
    label: "Journalist",
    title: "Research Desk",
    description: "Search topics, source spread, timelines, and connected entities.",
  },
  {
    label: "Media Analyst",
    title: "Analyst Console",
    description: "Trends, narratives, source intelligence, and daily summaries.",
  },
  {
    label: "Diaspora",
    title: "Daily Digest",
    description: "Simple view of top stories, sources, and saved topics.",
  },
];

function LoginScreen({ onLogin }: { onLogin: (user: User) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [selectedProfile, setSelectedProfile] = useState(dashboardProfiles[2]);
  const [status, setStatus] = useState("");

  async function signIn(loginEmail = email, loginPassword = password) {
    setStatus("Signing in...");
    try {
      const result = await api.login(loginEmail, loginPassword);
      localStorage.setItem("newsintel_token", result.access_token);
      localStorage.setItem("newsintel_user", JSON.stringify(result.user));
      setStatus("");
      onLogin(result.user);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Login failed");
    }
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    await signIn();
  }

  return (
    <main className="login-screen">
      <section className="login-hero">
        <div className="brand">
          <div className="brand-mark login-mark">NI</div>
          <div>
            <h1>NewsIntel</h1>
            <p>Balkan media intelligence</p>
          </div>
        </div>
        <div>
          <p className="eyebrow">Choose dashboard type</p>
          <h2>Pick the workspace, then sign in with your own account.</h2>
          <p>
            The dashboard type only explains what the user will see. Access is controlled by
            the email and password assigned to that person or organization.
          </p>
        </div>
        <div className="demo-login-grid">
          {dashboardProfiles.map((account) => (
            <button
              className={`demo-login-card ${selectedProfile.label === account.label ? "is-active" : ""}`}
              type="button"
              key={account.label}
              onClick={() => setSelectedProfile(account)}
            >
              <span>{account.label}</span>
              <strong>{account.title}</strong>
              <p>{account.description}</p>
            </button>
          ))}
        </div>
      </section>
      <form className="login-card" onSubmit={submit}>
        <div>
          <p className="eyebrow">Manual sign in</p>
          <h3>{selectedProfile.title}</h3>
          <p className="muted">Enter the credentials assigned to this user. Selecting a dashboard type does not grant access.</p>
        </div>
        <label>
          Email
          <input value={email} onChange={(event) => setEmail(event.target.value)} placeholder="name@organization.com" />
        </label>
        <label>
          Password
          <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} />
        </label>
        <button className="primary-button" type="submit">Sign In</button>
        {status ? <p className="muted">{status}</p> : null}
      </form>
    </main>
  );
}

const pressPrepTemplates = [
  {
    id: "factual_press_conference",
    label: "Factual Press Conference",
    objective: "Explain the party position using only sourced claims, dates, and official records.",
    requirements: "Prioritize multi-source claims, cite every factual point, separate opinion from verified facts, and list what still needs verification.",
    audience: "general public and journalists",
    tone: "statesmanlike",
    max_articles: 24,
  },
  {
    id: "attack_response",
    label: "Attack Response",
    objective: "Respond calmly to attacks without amplifying unsupported allegations.",
    requirements: "Identify the attack theme, preserve evidence, answer only source-supported claims, request correction where facts are unsupported, and avoid personal counterattacks.",
    audience: "media and supporters",
    tone: "firm but calm",
    max_articles: 20,
  },
  {
    id: "legal_review_hold",
    label: "Legal Review Hold",
    objective: "Prepare a holding statement while legal and factual review is still open.",
    requirements: "Avoid final legal conclusions, include citation-backed known facts, say what is being reviewed, and include clear legal-review warnings.",
    audience: "media, institutions, and public",
    tone: "careful and institutional",
    max_articles: 16,
  },
  {
    id: "campaign_announcement",
    label: "Campaign Announcement",
    objective: "Frame a proactive campaign message around current coverage and public concerns.",
    requirements: "Use recent coverage as context, avoid claiming public support without data, include concrete next steps, and prepare Q&A on likely criticism.",
    audience: "voters and local media",
    tone: "confident and constructive",
    max_articles: 20,
  },
];

function usageTone(value: number, limit?: number) {
  if (!limit || limit === -1) return "green";
  const pct = value / limit;
  if (pct >= 1) return "coral";
  if (pct >= 0.8) return "gold";
  return "green";
}

const planCards = [
  { plan: "Basic", price: "€199/mo", features: ["News monitoring", "Basic alerts", "PDF digest"], bestFor: "small public-interest monitoring" },
  { plan: "Pro", price: "€499/mo", features: ["Sentiment", "Story spread", "Entity dossiers"], bestFor: "PR agencies and media analysts" },
  { plan: "Political Defense", price: "custom", features: ["Response packs", "Case files", "Evidence archive"], bestFor: "political figures" },
  { plan: "Campaign", price: "custom", features: ["War room", "Press briefing composer", "Daily readiness"], bestFor: "parties and campaigns" },
];

function PlanMatrix() {
  return (
    <div className="brief-grid">
      {planCards.map((plan) => (
        <article className="brief-item" key={plan.plan}>
          <Pill tone="gold">{plan.price}</Pill>
          <strong>{plan.plan}</strong>
          <p>{plan.bestFor}</p>
          <div className="tag-row">
            {plan.features.map((feature) => <Pill key={`${plan.plan}-${feature}`}>{feature}</Pill>)}
          </div>
        </article>
      ))}
    </div>
  );
}

function SafetyNotice({ compact = false }: { compact?: boolean }) {
  return (
    <div className={compact ? "empty-state" : "drawer-section"}>
      <p className="eyebrow">Use Guardrails</p>
      <p className="muted">
        Outputs are intelligence drafts grounded in stored sources. Verify original URLs, dates, numbers, and legal claims before external use. Legal context is a research aid, not legal advice.
      </p>
    </div>
  );
}

export function App() {
  const [currentUser, setCurrentUser] = useState<User | undefined>(() => {
    const saved = localStorage.getItem("newsintel_user");
    return saved ? JSON.parse(saved) as User : undefined;
  });
  const [view, setView] = useState<View>("overview");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [language, setLanguage] = useState("");
  const [articleSourceId, setArticleSourceId] = useState("");
  const [articleEntityId, setArticleEntityId] = useState("");
  const [articleSourceType, setArticleSourceType] = useState("");
  const [minReliability, setMinReliability] = useState("");
  const [sentimentFilter, setSentimentFilter] = useState("");
  const [exactPhrase, setExactPhrase] = useState(false);
  const [dateBasis, setDateBasis] = useState("published");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [entityType, setEntityType] = useState("");
  const [selectedEntityId, setSelectedEntityId] = useState<number | undefined>();
  const [selectedArticle, setSelectedArticle] = useState<Article | undefined>();
  const [selectedResponsePack, setSelectedResponsePack] = useState<ResponsePack | undefined>();
  const packClientLanguage = selectedResponsePack?.client.language;
  const [selectedIncident, setSelectedIncident] = useState<Incident | undefined>();
  const [selectedTimeline, setSelectedTimeline] = useState<AttackTimeline | undefined>();
  const [responseDraftLanguage, setResponseDraftLanguage] = useState<DraftLanguage>("en");
  const [clientChatQuestion, setClientChatQuestion] = useState("What is the latest about me?");
  const [clientChatAnswer, setClientChatAnswer] = useState<ClientChatResponse | undefined>();
  const [clientChatConversationId, setClientChatConversationId] = useState<number | undefined>();
  const [clientChatStatus, setClientChatStatus] = useState("");
  const [selectedStoryCluster, setSelectedStoryCluster] = useState<StoryCluster | undefined>();
  const [selectedClientId, setSelectedClientId] = useState<number | undefined>();
  const [clientForm, setClientForm] = useState<ClientInput>({
    name: "",
    email: "",
    client_type: "political_figure",
    plan: "political_defense",
    country_code: "mk",
    language: "mk",
    risk_tolerance: "balanced",
    settings: {},
  });
  const [clientSaveStatus, setClientSaveStatus] = useState("");
  const [subscriptionForm, setSubscriptionForm] = useState<SubscriptionInput>({
    email: "",
    name: "",
    country_code: "mk",
    categories: [],
    frequency: "daily",
    format: "pdf",
  });
  const [subscriptionCategoriesText, setSubscriptionCategoriesText] = useState("");
  const [subscriptionStatus, setSubscriptionStatus] = useState("");
  const [watchlistForm, setWatchlistForm] = useState<WatchlistItemInput>({
    item_type: "keyword",
    label: "",
    value: "",
    entity_id: null,
    source_id: null,
    facebook_page_url: "",
    priority: 3,
    alert_enabled: true,
    response_assist_enabled: true,
    notes: "",
  });
  const [watchlistSaveStatus, setWatchlistSaveStatus] = useState("");
  const [responsePackStatus, setResponsePackStatus] = useState("");
  const [timelineStatus, setTimelineStatus] = useState("");
  const [incidentSaveStatus, setIncidentSaveStatus] = useState("");
  const [watchlistAlertStatus, setWatchlistAlertStatus] = useState("");
  const [incidentUpdateStatus, setIncidentUpdateStatus] = useState("");
  const [incidentReportStatus, setIncidentReportStatus] = useState("");
  const [responsePackReportStatus, setResponsePackReportStatus] = useState("");
  const [clientBriefReportStatus, setClientBriefReportStatus] = useState("");
  const [partyBriefingForm, setPartyBriefingForm] = useState<PartyBriefingInput>({
    topic: "",
    objective: "",
    requirements: "",
    audience: "general public",
    tone: "statesmanlike",
    include_entities: [],
    include_opponents: [],
    include_legal_context: true,
    date_from: "",
    date_to: "",
    include_watchlist: true,
    max_articles: 20,
  });
  const [partyEntitiesText, setPartyEntitiesText] = useState("");
  const [partyOpponentsText, setPartyOpponentsText] = useState("");
  const [partyBriefing, setPartyBriefing] = useState<PartyBriefing | undefined>();
  const [selectedSavedBriefing, setSelectedSavedBriefing] = useState<SavedBriefing | undefined>();
  const [partyBriefingStatus, setPartyBriefingStatus] = useState("");
  const [partyBriefingReportStatus, setPartyBriefingReportStatus] = useState("");
  const [savedBriefingStatus, setSavedBriefingStatus] = useState("");
  const [evidenceForm, setEvidenceForm] = useState<EvidenceInput>({
    url: "",
    title: "",
    source_name: "",
    evidence_type: "url",
    notes: "",
  });
  const [evidenceStatus, setEvidenceStatus] = useState("");
  const [entityPicker, setEntityPicker] = useState("");
  const [sourcePicker, setSourcePicker] = useState("");
  const [facebookPicker, setFacebookPicker] = useState("");

  function handleLogin(user: User) {
    setCurrentUser(user);
    setView(user.role === "client" ? "clients" : "overview");
    if (user.client_id) setSelectedClientId(user.client_id);
  }
  const [entityReviewStatus, setEntityReviewStatus] = useState("");
  const [entityLexiconStatus, setEntityLexiconStatus] = useState("");
  const [riskAlertStatus, setRiskAlertStatus] = useState("");
  const [opsStatus, setOpsStatus] = useState("");
  const [alertOpsStatus, setAlertOpsStatus] = useState("");
  const [sourceConfigStatus, setSourceConfigStatus] = useState("");
  const [selectedSourceDrilldown, setSelectedSourceDrilldown] = useState<SourceDrilldown | undefined>();
  const [scraperPreflightStatus, setScraperPreflightStatus] = useState("");
  const [selectedScraperPreflight, setSelectedScraperPreflight] = useState<ScraperPreflight | undefined>();
  const [storyStatus, setStoryStatus] = useState("");
  const [storyClusterStatusFilter, setStoryClusterStatusFilter] = useState("");
  const [storyClusterDays, setStoryClusterDays] = useState(30);
  const [mergeTargets, setMergeTargets] = useState<Record<number, string>>({});
  const [clientTab, setClientTab] = useState<ClientTab>("briefs");
  const [clientWindowDays, setClientWindowDays] = useState<7 | 30 | 90>(30);
  const [savedBoardSearch, setSavedBoardSearch] = useState("");
  const [savedBoardStatus, setSavedBoardStatus] = useState("");
  const [savedBoardType, setSavedBoardType] = useState("");
  const [savedBoardFolder, setSavedBoardFolder] = useState("");
  const [savedSearchName, setSavedSearchName] = useState("");
  const [savedSearchStatus, setSavedSearchStatus] = useState("");
  const queryClient = useQueryClient();
  useEffect(() => {
    function endRejectedSession() {
      setCurrentUser(undefined);
      queryClient.clear();
    }
    window.addEventListener(SESSION_EXPIRED_EVENT, endRejectedSession);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, endRejectedSession);
  }, [queryClient]);

  useEffect(() => {
    const match = DRAFT_LANGUAGES.find((item) => item.code === packClientLanguage);
    if (match) setResponseDraftLanguage(match.code);
  }, [packClientLanguage]);
  const workspaceComponents = useMemo<ClientWorkspaceComponents>(() => ({
    ArticleCard,
    RiskCard,
    IncidentCard,
  }), []);
  // Fetch what this user's own nav offers. Deriving both from visibleViews
  // is the point: a client's nav listed News, People & Orgs, Story Spread,
  // Trends and Alerts while a separate staff-only flag disabled every one of
  // those queries, so five of their six pages rendered empty.
  const allowedViews = useMemo(
    () => new Set(visibleViews(currentUser).map((item) => item.id)),
    [currentUser],
  );
  const canSeeView = useCallback(
    (id: View) => Boolean(currentUser) && allowedViews.has(id),
    [currentUser, allowedViews],
  );
  const staffAccess = currentUser?.role === "admin" || currentUser?.role === "analyst";
  // Same source of truth as every other page: a client always loads their own
  // workspace, staff load it while they are looking at it.
  const clientPageDataEnabled =
    canSeeView("clients") && (currentUser?.role === "client" || view === "clients");

  const health = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 60_000 });
  const countries = useQuery({
    queryKey: ["countries"],
    queryFn: api.countries,
    enabled: Boolean(currentUser),
  });
  const articles = useQuery({
    queryKey: [
      "articles",
      search,
      category,
      language,
      dateBasis,
      dateFrom,
      dateTo,
      articleSourceId,
      articleEntityId,
      articleSourceType,
      minReliability,
      sentimentFilter,
      exactPhrase,
    ],
    queryFn: () => api.articles(params({
      limit: 30,
      q: search,
      category,
      language,
      source_id: articleSourceId || undefined,
      entity_id: articleEntityId || undefined,
      source_type: articleSourceType || undefined,
      min_reliability: minReliability || undefined,
      sentiment: sentimentFilter || undefined,
      exact_phrase: exactPhrase ? "true" : undefined,
      date_basis: dateBasis,
      date_from: dateFrom ? `${dateFrom}T00:00:00` : undefined,
      date_to: dateTo ? `${dateTo}T23:59:59` : undefined,
    })),
    enabled: canSeeView("articles"),
  });
  const savedSearches = useQuery<SavedSearch[]>({
    queryKey: ["saved-searches", currentUser?.id],
    queryFn: api.savedSearches,
    enabled: canSeeView("articles"),
  });
  const entities = useQuery({
    queryKey: ["entities", search, entityType],
    queryFn: () => api.entities(params({ limit: 60, q: search, entity_type: entityType })),
    // Also the entity filter on the articles page.
    enabled: canSeeView("entities") || canSeeView("articles"),
  });
  const topicBriefing = useQuery<TopicBriefing>({
    queryKey: ["topic-briefing", search],
    queryFn: () => api.topicBriefing(search),
    enabled: canSeeView("articles") && search.trim().length >= 2,
  });
  // The overview charts trends too, so it cannot be gated to the trends page.
  const trends = useQuery({
    queryKey: ["trends"],
    queryFn: api.trends,
    enabled: canSeeView("trends") && ["trends", "demo", "overview"].includes(view),
  });
  const storyClusters = useQuery({
    queryKey: ["story-clusters", storyClusterStatusFilter, storyClusterDays],
    queryFn: () => api.storyClusters({
      days: storyClusterDays,
      status: storyClusterStatusFilter,
      limit: 36,
    }),
    enabled: canSeeView("stories"),
  });
  const storySpread = useQuery<StorySpread>({
    queryKey: ["story-spread"],
    queryFn: api.storySpread,
    enabled: canSeeView("demo"),
  });
  const politicalRisk = useQuery({ queryKey: ["political-risk"], queryFn: api.politicalRisk, enabled: canSeeView("overview") });
  const dailyBrief = useQuery({ queryKey: ["daily-brief"], queryFn: api.dailyBrief, enabled: canSeeView("overview") });
  // Category and source filters live on the articles page as well as overview.
  const categories = useQuery({ queryKey: ["categories"], queryFn: api.categories, enabled: canSeeView("articles") });
  const narratives = useQuery({ queryKey: ["narratives"], queryFn: api.narratives, enabled: canSeeView("overview") });
  const sources = useQuery({ queryKey: ["sources"], queryFn: api.sources, enabled: canSeeView("articles") });
  const timeline = useQuery({
    queryKey: ["timeline", dateBasis],
    queryFn: () => api.timeline(dateBasis),
    enabled: canSeeView("overview"),
  });
  const alerts = useQuery({ queryKey: ["alerts"], queryFn: api.alerts, enabled: canSeeView("alerts") });
  // Also the War Room, which picks the active client out of this list.
  // Fetched only on the Clients page, activeClientId was undefined
  // there, so the Party Briefing form -- the main thing on that page --
  // answered every submit with "Select or create a client first" until
  // the operator happened to visit Clients and come back.
  const clients = useQuery({
    queryKey: ["clients"],
    queryFn: api.clients,
    enabled: staffAccess && (view === "clients" || view === "demo"),
  });
  // Read by the watchlist form on a client workspace; the admin panel
  // fetches the same key for itself.
  const facebookPages = useQuery({
    queryKey: ["facebook-pages"],
    queryFn: api.facebookPages,
    enabled: currentUser?.role === "admin" && ["admin", "clients"].includes(view),
  });
  const {
    ingestionRunData,
    schedulerStatusData,
    liveOpsData,
    backupData,
    launchChecklistData,
    clientBriefReadinessData,
    sourceHealthData,
    sourceReliabilityData,
    sourceConfigValidationData,
    articleQualityData,
    intelligenceQAData,
    opsFixQueueData,
    entityQualityData,
    searchQualityData,
  } = useOperationsData({ role: currentUser?.role, view, staffAccess });

  /** Hiding a junk entity from a cleanup list. The row disappearing when
   *  the queue refetches is the feedback, so the status sentence is
   *  dropped; the review panel keeps its own. */
  function hideEntity(entityId: number) {
    void reviewEntity(queryClient, entityId, "hidden");
  }

  const activeClientId = currentUser?.role === "client"
    ? currentUser.client_id ?? undefined
    : selectedClientId ?? clients.data?.[0]?.id;
  const clientDashboard = useQuery({
    queryKey: ["client-dashboard", activeClientId, clientWindowDays],
    queryFn: () => api.clientDashboard(activeClientId!, clientWindowDays),
    enabled: Boolean(activeClientId && clientPageDataEnabled),
  });
  const clientDailyBrief = useQuery({
    queryKey: ["client-daily-brief", activeClientId],
    queryFn: () => api.clientDailyBrief(activeClientId!),
    enabled: Boolean(activeClientId && clientPageDataEnabled && clientDashboard.data?.client.client_type && clientDashboard.data.client.client_type !== "political_figure"),
  });
  // Only agencies watch several names, and the endpoint refuses anyone else.
  // The window comes from the control above the panel: pinned to seven
  // days with the window left out of the key, the desk printed "in the
  // last 7 days" under metrics the page had just computed over thirty,
  // and the selector did nothing to the one panel that fills the screen.
  const agencyTriage = useQuery({
    queryKey: ["agency-triage", activeClientId, clientWindowDays],
    queryFn: () => api.agencyTriage(activeClientId!, clientWindowDays),
    enabled: Boolean(
      activeClientId
      && clientPageDataEnabled
      && clientDashboard.data?.client.client_type === "pr_agency",
    ),
  });
  // Only clients who publish their own reporting carry the risk of
  // repeating an unconfirmed story, and the endpoint refuses anyone else.
  const verificationDesk = useQuery({
    queryKey: ["verification-desk", activeClientId],
    queryFn: () => api.verificationDesk(activeClientId!),
    enabled: Boolean(
      activeClientId
      && clientPageDataEnabled
      && ["journalist", "media_analyst"].includes(
        clientDashboard.data?.client.client_type || "",
      ),
    ),
  });
  // Only a client whose own name is the coverage has a previous line to
  // stay consistent with, and the endpoint refuses anyone else.
  const attackChanges = useQuery({
    queryKey: ["attack-changes", activeClientId],
    queryFn: () => api.attackChanges(activeClientId!),
    enabled: Boolean(
      activeClientId
      && clientPageDataEnabled
      && clientDashboard.data?.client.client_type === "political_figure",
    ),
  });
  const savedTopics = useQuery<SavedTopicWatch[]>({
    queryKey: ["client-saved-topics", activeClientId],
    queryFn: () => api.clientSavedTopics(activeClientId!),
    enabled: Boolean(activeClientId && clientPageDataEnabled && clientDashboard.data?.client.client_type && clientDashboard.data.client.client_type !== "political_figure"),
  });
  const reports = useQuery({
    queryKey: ["reports", activeClientId, currentUser?.role],
    queryFn: () => api.reports(currentUser?.role === "admin" || currentUser?.role === "analyst" ? activeClientId : undefined),
    enabled: Boolean(clientPageDataEnabled && currentUser && (currentUser.role !== "client" || clientDashboard.data)),
  });
  const subscriptions = useQuery<Subscription[]>({
    queryKey: ["subscriptions"],
    queryFn: api.subscriptions,
    enabled: staffAccess && view === "clients",
  });
  const savedBriefings = useQuery<SavedBriefing[]>({
    queryKey: ["saved-briefings", activeClientId],
    queryFn: () => api.savedBriefings(activeClientId!),
    enabled: Boolean(activeClientId && clientPageDataEnabled && clientDashboard.data),
  });
  const incidents = useQuery({
    queryKey: ["client-incidents", activeClientId],
    queryFn: () => api.incidents(activeClientId!),
    enabled: Boolean(activeClientId && clientPageDataEnabled && clientDashboard.data),
  });
  const evidence = useQuery({
    queryKey: ["incident-evidence", activeClientId, selectedIncident?.id],
    queryFn: () => api.evidence(activeClientId!, selectedIncident!.id),
    enabled: Boolean(activeClientId && clientPageDataEnabled && selectedIncident?.id),
  });

  const articleData = articles.data?.articles ?? [];
  const entityData = entities.data ?? [];
  const topicBriefingData = topicBriefing.data;
  const trendData = trends.data ?? [];
  const storyClusterData = storyClusters.data ?? [];
  const storySpreadData = storySpread.data;
  const politicalRiskData = politicalRisk.data;
  const dailyBriefData = dailyBrief.data;
  const categoryData = categories.data ?? [];
  const narrativeData = narratives.data ?? [];
  const sourceData = sources.data ?? [];
  const timelineData = timeline.data ?? [];
  const alertData = alerts.data ?? [];
  const clientData = clients.data ?? [];
  const clientDash = clientDashboard.data;
  const clientDailyBriefData = clientDailyBrief.data;
  const savedTopicData = savedTopics.data ?? [];
  const reportData = reports.data ?? [];
  const subscriptionData = subscriptions.data ?? [];
  const savedBriefingData = savedBriefings.data ?? [];
  const savedSearchData = savedSearches.data ?? [];
  const incidentData = incidents.data ?? [];
  const evidenceData = evidence.data ?? [];
  const facebookPageData = facebookPages.data ?? [];
  const selectedEntity = entityData.find((entity) => String(entity.id) === entityPicker);
  const selectedSource = sourceData.find((source) => String(source.source_id) === sourcePicker);
  const selectedFacebookPage = facebookPageData.find((page) => String(page.id) === facebookPicker);
  const country = countries.data?.[0];
  const apiOnline = health.data?.status === "ok";
  const navigation = visibleViews(currentUser);
  const modeClient = clientDash?.client || clientData.find((client) => client.id === activeClientId);
  const isPoliticalFigureClient = clientDash?.client.client_type === "political_figure";
  const visibleClientTabs = clientTabItems(clientDash?.client, staffAccess);

  useEffect(() => {
    setClientChatConversationId(undefined);
    setClientChatAnswer(undefined);
    setClientChatStatus("");
  }, [activeClientId]);

  // A party client used to be bounced straight back to the war room
  // whenever they chose the Opposition tab, while the tab bar kept
  // offering it: a dead button on the one screen a war room wants,
  // the attack signals. The view behind it is the same one every
  // other persona reaches and renders fine. From the first commit,
  // with no reason recorded.

  useEffect(() => {
    if (!navigation.some((item) => item.id === view)) {
      setView(navigation[0]?.id ?? "clients");
    }
  }, [navigation, view]);

  const brief = useMemo(() => {
    const topTrend = trendData[0];
    const topCategory = categoryData[0];
    const newest = articleData[0];
    return [
      {
        title: topTrend ? `${topTrend.name} is the strongest signal` : "No trend signal yet",
        body: topTrend
          ? `${topTrend.recent_mentions} mentions across ${topTrend.recent_articles} articles, currently ${topTrend.trend_direction}.`
          : "Ingest and process more articles to build momentum scoring.",
        icon: Brain,
      },
      {
        title: topCategory ? `${topCategory.category} leads coverage` : "Category mix pending",
        body: topCategory ? `${topCategory.article_count} recent articles are classified under this category.` : "Categories appear after processing.",
        icon: Activity,
      },
      {
        title: newest ? "Latest article is ready" : "No articles loaded",
        body: newest ? `${newest.source_name}: ${newest.title}` : "The article list is empty for the current filters.",
        icon: BookOpenText,
      },
    ];
  }, [articleData, categoryData, trendData]);

  function refreshAll() {
    queryClient.invalidateQueries();
  }

  function activeSearchFilters() {
    return {
      category: category || undefined,
      language: language || undefined,
      source_id: articleSourceId || undefined,
      entity_id: articleEntityId || undefined,
      source_type: articleSourceType || undefined,
      min_reliability: minReliability || undefined,
      sentiment: sentimentFilter || undefined,
      exact_phrase: exactPhrase || undefined,
      date_basis: dateBasis,
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
    };
  }

  async function saveCurrentSearch(event: React.FormEvent) {
    event.preventDefault();
    const title = savedSearchName.trim() || search.trim() || "Saved article search";
    setSavedSearchStatus("Saving search...");
    try {
      await api.createSavedSearch({
        title,
        query: search.trim(),
        filters: activeSearchFilters(),
      });
      setSavedSearchName("");
      setSavedSearchStatus("Search saved privately.");
      queryClient.invalidateQueries({ queryKey: ["saved-searches", currentUser?.id] });
    } catch (error) {
      setSavedSearchStatus(error instanceof Error ? error.message : "Could not save search");
    }
  }

  function applySavedSearch(item: SavedSearch) {
    const filters = item.filters || {};
    setSearch(item.query || "");
    setCategory(String(filters.category || ""));
    setLanguage(String(filters.language || ""));
    setArticleSourceId(String(filters.source_id || ""));
    setArticleEntityId(String(filters.entity_id || ""));
    setArticleSourceType(String(filters.source_type || ""));
    setMinReliability(String(filters.min_reliability || ""));
    setSentimentFilter(String(filters.sentiment || ""));
    setExactPhrase(Boolean(filters.exact_phrase));
    setDateBasis(String(filters.date_basis || "published"));
    setDateFrom(String(filters.date_from || ""));
    setDateTo(String(filters.date_to || ""));
    setSavedSearchStatus(`Opened ${item.title}.`);
    setView("articles");
  }

  async function removeSavedSearch(searchId: number) {
    setSavedSearchStatus("Removing saved search...");
    try {
      await api.deleteSavedSearch(searchId);
      setSavedSearchStatus("Saved search removed.");
      queryClient.invalidateQueries({ queryKey: ["saved-searches", currentUser?.id] });
    } catch (error) {
      setSavedSearchStatus(error instanceof Error ? error.message : "Could not remove search");
    }
  }

  async function signOut() {
    try {
      await api.logout();
    } catch {
      // Local session cleanup is enough for this first auth layer.
    }
    localStorage.removeItem("newsintel_token");
    localStorage.removeItem("newsintel_user");
    setCurrentUser(undefined);
    queryClient.clear();
  }



  async function rebuildStoryClusters() {
    try {
      await api.rebuildStoryClusters();
      queryClient.invalidateQueries({ queryKey: ["story-clusters"] });
      queryClient.invalidateQueries({ queryKey: ["story-spread"] });
      queryClient.invalidateQueries({ queryKey: ["intelligence-qa"] });
      queryClient.invalidateQueries({ queryKey: ["ops-fix-queue"] });
    } catch {
      // Manual rebuild is a convenience; the CLI script remains the fallback.
    }
  }

  async function createRiskAlert(suggestion: PoliticalRisk["alert_suggestions"][number]) {
    setRiskAlertStatus("Creating alert...");
    try {
      await api.createRiskAlertSuggestion({
        suggestion_type: suggestion.type,
        label: suggestion.label,
        criteria: suggestion.criteria,
        user_email: currentUser?.email || "admin@newsintel.local",
        country_code: "mk",
        channel: "in_app",
        cooldown_minutes: 60,
      });
      setRiskAlertStatus("Alert created. It will appear in Alerts.");
      queryClient.invalidateQueries({ queryKey: ["alerts"] });
    } catch (error) {
      setRiskAlertStatus(error instanceof Error ? error.message : "Alert creation failed");
    }
  }


  async function processQueueNow() {
    await ops.processQueueNow(queryClient, setOpsStatus);
  }

  async function runIngestionNow() {
    await ops.runIngestionNow(queryClient, setOpsStatus);
  }

  /** Editing a source from the health panel or the drilldown drawer.
   *  Neither shows a status sentence; the refreshed row is the feedback. */
  function editSource(sourceId: number, input: SourceUpdateInput) {
    void updateSourceConfig(queryClient, sourceId, input);
  }

  async function openSourceDrilldown(sourceName: string) {
    setSourceConfigStatus("Loading source drilldown...");
    try {
      const result = await api.sourceDrilldown(sourceName);
      setSelectedSourceDrilldown(result);
      setSourceConfigStatus("");
    } catch (error) {
      setSourceConfigStatus(error instanceof Error ? error.message : "Could not load source drilldown");
    }
  }

  async function runSourcePreflight(sourceId: number) {
    setScraperPreflightStatus("Running scraper preflight...");
    try {
      const result = await api.sourcePreflight(sourceId);
      setSelectedScraperPreflight(result);
      setScraperPreflightStatus(`${result.source_name}: ${result.status}, ${result.success_count}/${result.discovered_urls} extracted.`);
    } catch (error) {
      setScraperPreflightStatus(error instanceof Error ? error.message : "Scraper preflight failed");
    }
  }

  async function deactivateAlert(alertId: number) {
    setAlertOpsStatus("Updating alert...");
    try {
      await api.deleteAlert(alertId);
      setAlertOpsStatus("Alert deactivated.");
      queryClient.invalidateQueries({ queryKey: ["alerts"] });
    } catch (error) {
      setAlertOpsStatus(error instanceof Error ? error.message : "Could not deactivate alert");
    }
  }

  async function saveClient(event: React.FormEvent) {
    event.preventDefault();
    setClientSaveStatus("Saving...");
    try {
      const created = await api.createClient(clientForm);
      setSelectedClientId(created.id);
      setClientSaveStatus("Saved");
      setClientForm({
        ...clientForm,
        name: "",
        email: "",
      });
      queryClient.invalidateQueries({ queryKey: ["clients"] });
    } catch (error) {
      setClientSaveStatus(error instanceof Error ? error.message : "Save failed");
    }
  }


  async function createDigestSubscription(event: React.FormEvent) {
    event.preventDefault();
    setSubscriptionStatus("Saving subscription...");
    const categories = subscriptionCategoriesText
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
    try {
      const created = await api.createSubscription({
        ...subscriptionForm,
        categories: categories.length ? categories : [],
      });
      setSubscriptionStatus(`Subscription saved for ${created.email}.`);
      queryClient.invalidateQueries({ queryKey: ["subscriptions"] });
      setSubscriptionForm({
        email: "",
        name: "",
        country_code: "mk",
        categories: [],
        frequency: "daily",
        format: "pdf",
      });
      setSubscriptionCategoriesText("");
    } catch (error) {
      setSubscriptionStatus(error instanceof Error ? error.message : "Could not save subscription");
    }
  }

  async function cancelDigestSubscription(subscriptionId: number) {
    setSubscriptionStatus("Cancelling subscription...");
    try {
      await api.cancelSubscription(subscriptionId);
      setSubscriptionStatus("Subscription cancelled.");
      queryClient.invalidateQueries({ queryKey: ["subscriptions"] });
    } catch (error) {
      setSubscriptionStatus(error instanceof Error ? error.message : "Could not cancel subscription");
    }
  }

  function prefillSubscriptionFromClient() {
    const client = clientDash?.client ?? clientData.find((item) => item.id === activeClientId);
    setSubscriptionForm({
      email: client?.email || "",
      name: client?.name || "",
      country_code: client?.country_code || "mk",
      categories: [],
      frequency: "daily",
      format: "pdf",
    });
    setSubscriptionCategoriesText("");
    setClientTab("reports");
  }

  async function saveWatchlistItem(event: React.FormEvent) {
    event.preventDefault();
    if (!activeClientId) {
      setWatchlistSaveStatus("Select or create a client first");
      return;
    }
    setWatchlistSaveStatus("Saving...");
    try {
      const inferred = inferWatchlistPayload();
      const payload: WatchlistItemInput = {
        ...watchlistForm,
        ...inferred,
        entity_id: inferred.entity_id ?? watchlistForm.entity_id ?? null,
        source_id: inferred.source_id ?? watchlistForm.source_id ?? null,
        facebook_page_url: (inferred.facebook_page_url ?? watchlistForm.facebook_page_url) || undefined,
      };
      await api.addWatchlistItem(activeClientId, payload);
      setWatchlistSaveStatus("Saved");
      setWatchlistForm({
        ...watchlistForm,
        label: "",
        value: "",
        entity_id: null,
        source_id: null,
        facebook_page_url: "",
        notes: "",
      });
      setEntityPicker("");
      setSourcePicker("");
      setFacebookPicker("");
      queryClient.invalidateQueries({ queryKey: ["client-dashboard", activeClientId] });
    } catch (error) {
      setWatchlistSaveStatus(error instanceof Error ? error.message : "Save failed");
    }
  }

  function updateWatchlistType(itemType: string) {
    setWatchlistForm({
      ...watchlistForm,
      item_type: itemType,
      label: "",
      value: "",
      entity_id: null,
      source_id: null,
      facebook_page_url: "",
    });
    setEntityPicker("");
    setSourcePicker("");
    setFacebookPicker("");
  }

  async function askClientChat(questionOverride?: string) {
    if (!activeClientId) return;
    const question = (questionOverride ?? clientChatQuestion).trim();
    if (!question) return;
    setClientChatQuestion(question);
    setClientChatStatus("Searching permitted client data...");
    try {
      const answer = await api.clientChat(activeClientId, {
        question,
        days: 30,
        mode: "auto",
        include_wider_context: currentUser?.role === "admin" || currentUser?.role === "analyst",
        conversation_id: clientChatConversationId,
      });
      setClientChatAnswer(answer);
      setClientChatConversationId(answer.conversation_id);
      setClientChatStatus(answer.saved_briefing_id ? `Saved to chat history #${answer.saved_briefing_id}.` : "Answer ready.");
      queryClient.invalidateQueries({ queryKey: ["saved-briefings", activeClientId] });
    } catch (error) {
      setClientChatStatus(error instanceof Error ? error.message : "Could not answer from client data");
    }
  }

  function startNewClientChat() {
    setClientChatConversationId(undefined);
    setClientChatAnswer(undefined);
    setClientChatQuestion("");
    setClientChatStatus("New conversation ready.");
  }

  async function openResponsePack(watchlistItemId: number) {
    if (!activeClientId) return;
    setResponsePackStatus("Preparing response pack...");
    try {
      const pack = await api.responsePack(activeClientId, watchlistItemId);
      setSelectedResponsePack(pack);
      setResponseDraftLanguage("en");
      setResponsePackStatus("");
    } catch (error) {
      setResponsePackStatus(error instanceof Error ? error.message : "Could not prepare response pack");
    }
  }

  async function saveRiskItemAsIncident(watchlistItemId: number) {
    if (!activeClientId) return;
    setIncidentSaveStatus("Preparing case file...");
    setIncidentSaveStatus(await clientRisk.saveRiskItemAsIncident(queryClient, activeClientId, watchlistItemId));
  }

  async function createWatchlistAlert(itemId: number) {
    const item = clientDash?.watchlist.find((entry) => entry.id === itemId);
    if (!item) return;
    setWatchlistAlertStatus("Creating watchlist alert...");
    setWatchlistAlertStatus(await clientRisk.createWatchlistAlert(
      queryClient, item, currentUser?.email || "admin@newsintel.local",
      activeClientId,
    ));
  }

  async function createSavedTopicAlert(topic: SavedTopicWatch, alertMode: "new_article" | "multi_source" | "attack_language") {
    setWatchlistAlertStatus("Creating topic alert...");
    const baseCriteria = {
      keywords: [topic.watchlist_item.value || topic.watchlist_item.label],
      match_all: false,
      watchlist_item_id: topic.watchlist_item.id,
      // The account this is for, so it reaches them whoever set it up.
      ...(activeClientId !== undefined ? { client_id: activeClientId } : {}),
    };
    const alertConfig = alertMode === "multi_source"
      ? { alert_type: "story_spread", criteria: { ...baseCriteria, min_sources: 2 } }
      : alertMode === "attack_language"
        ? { alert_type: "attack_theme", criteria: { ...baseCriteria, attack_language: true } }
        : { alert_type: "keyword", criteria: baseCriteria };
    try {
      await api.createAlert({
        name: `${topic.watchlist_item.label}: ${alertMode.replaceAll("_", " ")}`,
        user_email: currentUser?.email || "admin@newsintel.local",
        alert_type: alertConfig.alert_type,
        channel: "in_app",
        criteria: alertConfig.criteria,
        country_code: "mk",
        cooldown_minutes: alertMode === "new_article" ? 60 : 30,
      });
      setWatchlistAlertStatus(`Topic alert created for ${topic.watchlist_item.label}.`);
      queryClient.invalidateQueries({ queryKey: ["alerts"] });
    } catch (error) {
      setWatchlistAlertStatus(error instanceof Error ? error.message : "Could not create topic alert");
    }
  }

  async function createStoryClusterAlert(cluster: StoryCluster) {
    setStoryStatus("Creating story spread alert...");
    try {
      await api.createAlert({
        name: `Story spread: ${cluster.title.slice(0, 80)}`,
        user_email: currentUser?.email || "admin@newsintel.local",
        alert_type: "story_spread",
        channel: "in_app",
        criteria: {
          cluster_id: cluster.id,
          min_sources: Math.max(2, cluster.source_count),
          title: cluster.title,
          country_code: cluster.country_code,
        },
        country_code: cluster.country_code,
        cooldown_minutes: 30,
      });
      setStoryStatus("Story spread alert created.");
      queryClient.invalidateQueries({ queryKey: ["alerts"] });
    } catch (error) {
      setStoryStatus(error instanceof Error ? error.message : "Could not create story alert");
    }
  }

  async function openAttackTimeline(watchlistItemId: number) {
    if (!activeClientId) return;
    setTimelineStatus("Loading timeline...");
    try {
      const timeline = await api.attackTimeline(activeClientId, watchlistItemId);
      setSelectedTimeline(timeline);
      setTimelineStatus("");
    } catch (error) {
      setTimelineStatus(error instanceof Error ? error.message : "Could not load timeline");
    }
  }

  async function loadResponsePackTimeline() {
    if (!activeClientId || !selectedResponsePack) return;
    setResponsePackStatus("Loading attack timeline...");
    try {
      const timeline = await api.attackTimeline(activeClientId, selectedResponsePack.watchlist_item.id);
      setSelectedTimeline(timeline);
      setResponsePackStatus("Attack timeline loaded.");
    } catch (error) {
      setResponsePackStatus(error instanceof Error ? error.message : "Could not load attack timeline");
    }
  }

  async function saveResponsePackAsIncident() {
    if (!activeClientId || !selectedResponsePack) return;
    setIncidentSaveStatus("Saving case...");
    try {
      await api.createIncident(activeClientId, {
        watchlist_item_id: selectedResponsePack.watchlist_item.id,
        title: selectedResponsePack.watchlist_item.label,
        severity: selectedResponsePack.severity,
        status: selectedResponsePack.severity === "critical" ? "legal_review" : "open",
        summary: selectedResponsePack.situation_summary,
        recommended_posture: selectedResponsePack.recommended_posture,
        legal_review_flags: selectedResponsePack.legal_review_flags,
        evidence_steps: selectedResponsePack.evidence_steps,
        draft_responses: selectedResponsePack.draft_responses,
        source_article_ids: selectedResponsePack.source_articles.map((article) => article.id),
      });
      setIncidentSaveStatus("Case saved");
      queryClient.invalidateQueries({ queryKey: ["client-incidents", activeClientId] });
    } catch (error) {
      setIncidentSaveStatus(error instanceof Error ? error.message : "Could not save case");
    }
  }

  async function updateIncidentStatus(status: string) {
    if (!activeClientId || !selectedIncident) return;
    setIncidentUpdateStatus("Updating...");
    try {
      const updated = await api.updateIncident(activeClientId, selectedIncident.id, { status });
      setSelectedIncident(updated);
      setIncidentUpdateStatus("Updated");
      queryClient.invalidateQueries({ queryKey: ["client-incidents", activeClientId] });
    } catch (error) {
      setIncidentUpdateStatus(error instanceof Error ? error.message : "Could not update case");
    }
  }

  function updateResponseDraftStatus(draft: ResponseDraft, status: string) {
    if (!selectedResponsePack) return;
    const draftKey = draft.version_id || draft.tone;
    const updatedDrafts = selectedResponsePack.draft_responses.map((item) => {
      const itemKey = item.version_id || item.tone;
      if (itemKey !== draftKey) return item;
      const publicReadiness = status === "public_ready" ? "usable_with_citations" : status === "legal_review" ? "hold" : item.public_readiness;
      return { ...item, status, public_readiness: publicReadiness };
    });
    setSelectedResponsePack({ ...selectedResponsePack, draft_responses: updatedDrafts });
    setResponsePackReportStatus("Draft status updated. Save the pack or case to persist it.");
  }

  async function updateIncidentDraftStatus(draft: ResponseDraft, status: string) {
    if (!activeClientId || !selectedIncident) return;
    const draftKey = draft.version_id || draft.tone;
    const updatedDrafts = selectedIncident.draft_responses.map((item) => {
      const itemKey = item.version_id || item.tone;
      if (itemKey !== draftKey) return item;
      const publicReadiness = status === "public_ready" ? "usable_with_citations" : status === "legal_review" ? "hold" : item.public_readiness;
      return { ...item, status, public_readiness: publicReadiness };
    });
    setIncidentUpdateStatus("Updating draft status...");
    try {
      const updated = await api.updateIncident(activeClientId, selectedIncident.id, { draft_responses: updatedDrafts });
      setSelectedIncident(updated);
      setIncidentUpdateStatus("Draft status updated.");
      queryClient.invalidateQueries({ queryKey: ["client-incidents", activeClientId] });
    } catch (error) {
      setIncidentUpdateStatus(error instanceof Error ? error.message : "Could not update draft status");
    }
  }

  async function saveEvidence(event: React.FormEvent) {
    event.preventDefault();
    if (!activeClientId || !selectedIncident) return;
    setEvidenceStatus("Saving evidence...");
    try {
      await api.createEvidence(activeClientId, selectedIncident.id, evidenceForm);
      setEvidenceForm({
        url: "",
        title: "",
        source_name: "",
        evidence_type: "url",
        notes: "",
      });
      setEvidenceStatus("Evidence saved");
      queryClient.invalidateQueries({ queryKey: ["incident-evidence", activeClientId, selectedIncident.id] });
    } catch (error) {
      setEvidenceStatus(error instanceof Error ? error.message : "Could not save evidence");
    }
  }

  async function generateIncidentPdf() {
    if (!activeClientId || !selectedIncident) return;
    setIncidentReportStatus("Generating PDF...");
    try {
      const report = await api.generateIncidentReport(activeClientId, selectedIncident.id);
      const url = `${API_BASE}/api/v1/reports/${report.report_id}/download`;
      window.open(url, "_blank", "noopener,noreferrer");
      setIncidentReportStatus(`PDF ready: report #${report.report_id}`);
    } catch (error) {
      setIncidentReportStatus(error instanceof Error ? error.message : "Could not generate PDF");
    }
  }

  function partyBriefingPayload(): PartyBriefingInput {
    const splitList = (value: string) => value.split(",").map((item) => item.trim()).filter(Boolean);
    return {
      ...partyBriefingForm,
      include_entities: splitList(partyEntitiesText),
      include_opponents: splitList(partyOpponentsText),
      date_from: partyBriefingForm.date_from ? `${partyBriefingForm.date_from}T00:00:00` : undefined,
      date_to: partyBriefingForm.date_to ? `${partyBriefingForm.date_to}T23:59:59` : undefined,
    };
  }

  function applyPressPrepTemplate(template: (typeof pressPrepTemplates)[number]) {
    setPartyBriefingForm({
      ...partyBriefingForm,
      objective: template.objective,
      requirements: template.requirements,
      audience: template.audience,
      tone: template.tone,
      include_legal_context: true,
      include_watchlist: true,
      max_articles: template.max_articles,
    });
    setPartyBriefingStatus(`${template.label} template applied.`);
  }

  async function preparePartyBriefing(event?: React.FormEvent) {
    event?.preventDefault();
    if (!activeClientId) {
      setPartyBriefingStatus("Select or create a client first");
      return;
    }
    setPartyBriefingStatus("Preparing briefing...");
    try {
      const briefing = await api.partyBriefing(activeClientId, partyBriefingPayload());
      setPartyBriefing(briefing);
      setPartyBriefingStatus("Briefing ready");
    } catch (error) {
      setPartyBriefingStatus(error instanceof Error ? error.message : "Could not prepare briefing");
    }
  }

  async function generatePartyBriefingPdf() {
    if (!activeClientId) return;
    setPartyBriefingReportStatus("Generating briefing PDF...");
    try {
      const report = await api.generatePartyBriefingReport(activeClientId, partyBriefingPayload());
      window.open(`${API_BASE}/api/v1/reports/${report.report_id}/download`, "_blank", "noopener,noreferrer");
      setPartyBriefingReportStatus(`PDF ready: report #${report.report_id}`);
      queryClient.invalidateQueries({ queryKey: ["reports"] });
    } catch (error) {
      setPartyBriefingReportStatus(error instanceof Error ? error.message : "Could not generate briefing PDF");
    }
  }

  async function generateClientBriefPdf() {
    if (!activeClientId) return;
    setClientBriefReportStatus("Generating client brief PDF...");
    try {
      const report = await api.generateClientDailyBriefReport(activeClientId);
      window.open(`${API_BASE}/api/v1/reports/${report.report_id}/download`, "_blank", "noopener,noreferrer");
      setClientBriefReportStatus(`PDF ready: report #${report.report_id}`);
      queryClient.invalidateQueries({ queryKey: ["reports"] });
    } catch (error) {
      setClientBriefReportStatus(error instanceof Error ? error.message : "Could not generate client brief PDF");
    }
  }

  async function generateResponsePackPdf() {
    if (!activeClientId || !selectedResponsePack) return;
    setResponsePackReportStatus("Generating response PDF...");
    try {
      const report = await api.generateResponsePackReport(activeClientId, selectedResponsePack.watchlist_item.id);
      window.open(`${API_BASE}/api/v1/reports/${report.report_id}/download`, "_blank", "noopener,noreferrer");
      setResponsePackReportStatus(`PDF ready: report #${report.report_id}`);
      queryClient.invalidateQueries({ queryKey: ["reports"] });
    } catch (error) {
      setResponsePackReportStatus(error instanceof Error ? error.message : "Could not generate response PDF");
    }
  }

  async function saveStructuredBriefing(input: SavedBriefingInput) {
    if (!activeClientId) return;
    setSavedBriefingStatus("Saving briefing...");
    try {
      const saved = await api.createSavedBriefing(activeClientId, input);
      setSelectedSavedBriefing(saved);
      setSavedBriefingStatus("Briefing saved.");
      queryClient.invalidateQueries({ queryKey: ["saved-briefings", activeClientId] });
    } catch (error) {
      setSavedBriefingStatus(error instanceof Error ? error.message : "Could not save briefing");
    }
  }

  async function updateSavedBriefing(briefingId: number, input: Partial<SavedBriefingInput>) {
    if (!activeClientId) return;
    setSavedBriefingStatus("Updating saved briefing...");
    try {
      const saved = await api.updateSavedBriefing(activeClientId, briefingId, input);
      setSelectedSavedBriefing(saved);
      setSavedBriefingStatus("Saved briefing updated.");
      queryClient.invalidateQueries({ queryKey: ["saved-briefings", activeClientId] });
    } catch (error) {
      setSavedBriefingStatus(error instanceof Error ? error.message : "Could not update briefing");
    }
  }

  async function duplicateSavedBriefing(briefingId: number) {
    if (!activeClientId) return;
    setSavedBriefingStatus("Duplicating briefing...");
    try {
      const saved = await api.duplicateSavedBriefing(activeClientId, briefingId);
      setSelectedSavedBriefing(saved);
      setSavedBriefingStatus("Briefing duplicated as a reusable template.");
      queryClient.invalidateQueries({ queryKey: ["saved-briefings", activeClientId] });
    } catch (error) {
      setSavedBriefingStatus(error instanceof Error ? error.message : "Could not duplicate briefing");
    }
  }

  async function exportSavedBriefing(briefingId: number) {
    if (!activeClientId) return;
    setSavedBriefingStatus("Generating saved briefing PDF...");
    try {
      const report = await api.generateSavedBriefingReport(activeClientId, briefingId);
      window.open(`${API_BASE}/api/v1/reports/${report.report_id}/download`, "_blank", "noopener,noreferrer");
      setSavedBriefingStatus(`PDF ready: report #${report.report_id}`);
      queryClient.invalidateQueries({ queryKey: ["saved-briefings", activeClientId] });
      queryClient.invalidateQueries({ queryKey: ["reports"] });
    } catch (error) {
      setSavedBriefingStatus(error instanceof Error ? error.message : "Could not export saved briefing");
    }
  }

  function savePartyBriefing() {
    if (!partyBriefing) return;
    saveStructuredBriefing({
      briefing_type: "party_briefing",
      title: `Party Briefing - ${partyBriefing.topic}`,
      country_code: partyBriefing.client.country_code,
      topic: partyBriefing.topic,
      payload: partyBriefing as unknown as Record<string, unknown>,
      source_article_ids: partyBriefing.source_articles.map((article) => article.id),
      confidence: partyBriefing.confidence,
    });
  }

  function saveClientDailyBrief() {
    if (!clientDailyBriefData) return;
    saveStructuredBriefing({
      briefing_type: "client_daily_brief",
      title: clientDailyBriefData.headline,
      country_code: clientDailyBriefData.client.country_code,
      payload: clientDailyBriefData as unknown as Record<string, unknown>,
      source_article_ids: clientDailyBriefData.matched_articles.map((article) => article.id),
      confidence: { risk_items: clientDailyBriefData.risk_items.length },
    });
  }

  function saveResponsePack() {
    if (!selectedResponsePack) return;
    saveStructuredBriefing({
      briefing_type: "response_pack",
      title: `Response Pack - ${selectedResponsePack.watchlist_item.label}`,
      country_code: selectedResponsePack.client.country_code,
      topic: selectedResponsePack.watchlist_item.label,
      watchlist_item_id: selectedResponsePack.watchlist_item.id,
      payload: selectedResponsePack as unknown as Record<string, unknown>,
      source_article_ids: selectedResponsePack.source_articles.map((article) => article.id),
      confidence: selectedResponsePack.confidence,
    });
  }

  function saveTopicBriefing() {
    if (!topicBriefingData || !activeClientId) return;
    saveStructuredBriefing({
      briefing_type: "topic_briefing",
      title: `Topic Briefing - ${topicBriefingData.query}`,
      country_code: topicBriefingData.country_code,
      topic: topicBriefingData.query,
      payload: topicBriefingData as unknown as Record<string, unknown>,
      source_article_ids: topicBriefingData.recent_articles.map((article) => article.id),
      confidence: { validation_status: topicBriefingData.validation_status, source_count: topicBriefingData.source_count },
    });
  }

  async function copyTextToClipboard(text: string, statusSetter: (message: string) => void, readyMessage: string) {
    try {
      await navigator.clipboard.writeText(text);
      statusSetter(readyMessage);
    } catch {
      statusSetter("Clipboard is unavailable in this browser.");
    }
  }

  function partyBriefingCopyText() {
    if (!partyBriefing) return "";
    const strategy = partyBriefing.briefing_strategy || {};
    return [
      `Party Briefing: ${partyBriefing.topic}`,
      partyBriefing.audience ? `Audience: ${partyBriefing.audience}` : "",
      partyBriefing.tone ? `Tone: ${partyBriefing.tone}` : "",
      `Confidence: ${partyBriefing.confidence.score ?? "-"} / 100 (${partyBriefing.confidence.level || "unknown"})`,
      `Source depth: ${partyBriefing.confidence.article_count ?? 0} articles / ${partyBriefing.confidence.source_count ?? 0} sources`,
      strategy.public_posture ? `Press strategy: ${strategy.public_posture}` : "",
      strategy.primary_line ? `Primary line: ${strategy.primary_line}` : "",
      strategy.publication_gate ? `Publication gate: ${strategy.publication_gate}` : "",
      "",
      partyBriefing.coverage_summary,
      "",
      "Press statement:",
      partyBriefing.draft_outputs.press_statement || "",
      "",
      "Short social response:",
      partyBriefing.draft_outputs.short_social_response || "",
      "",
      "Talking points:",
      ...partyBriefing.suggested_talking_points.map((point) => `- ${point}`),
      "",
      "Citation pack:",
      ...partyBriefing.citation_pack.map((item) => `- [${item.label}] ${item.source_name || "Unknown"}: ${item.claim || item.inline} ${item.url || ""}`.trim()),
      "",
      // Pasted into a comms thread, the citation pack above reads as
      // one undifferentiated list. Whether a line was independently
      // carried is the thing the recipient most needs and the one
      // thing the paste did not carry.
      ...evidenceStandingLines(partyBriefing),
      "Claims to verify:",
      ...partyBriefing.claims_to_verify.map((point) => `- ${point}`),
      "",
      "Do not say unless verified:",
      ...partyBriefing.do_not_say_unless_verified.map((point) => `- ${point}`),
      "",
      "Strategy avoid-list:",
      ...(strategy.claims_to_avoid ?? []).map((point) => `- ${point}`),
    ].join("\n");
  }

  function responsePackCopyText() {
    if (!selectedResponsePack) return "";
    const firstDraftItem =
      selectedResponsePack.draft_responses.find((draft) => draft.status === "public_ready" || draft.status === "approved") ||
      selectedResponsePack.draft_responses[0];
    const firstDraft = firstDraftItem ? draftBody(firstDraftItem, responseDraftLanguage) : "";
    const strategy = selectedResponsePack.response_strategy || {};
    return [
      selectedResponsePack.situation_summary,
      "",
      `Posture: ${selectedResponsePack.recommended_posture}`,
      strategy.public_posture ? `Strategy: ${strategy.public_posture}` : "",
      strategy.primary_line ? `Primary line: ${strategy.primary_line}` : "",
      strategy.publication_gate ? `Publication gate: ${strategy.publication_gate}` : "",
      firstDraftItem?.status ? `Draft status: ${firstDraftItem.status.replaceAll("_", " ")}` : "",
      `Language: ${draftLanguageLabel(responseDraftLanguage)}`,
      `Confidence: ${selectedResponsePack.confidence.score ?? "-"} / 100 (${selectedResponsePack.confidence.level || "unknown"})`,
      `Source depth: ${selectedResponsePack.confidence.article_count ?? 0} articles / ${selectedResponsePack.confidence.source_count ?? 0} sources`,
      "",
      "Suggested response:",
      firstDraft,
      "",
      "Citation pack:",
      ...selectedResponsePack.citation_pack.map((item) => `- [${item.label}] ${item.source_name || "Unknown"}: ${item.claim || item.inline} ${item.url || ""}`.trim()),
      "",
      "Verify before publishing:",
      ...selectedResponsePack.claims_to_verify.map((point) => `- ${point}`),
      "",
      "Do not claim yet:",
      ...(strategy.claims_to_avoid ?? []).map((point) => `- ${point}`),
    ].join("\n");
  }

  async function generateDemoBriefing(topic: string, objective: string, requirements: string) {
    setPartyBriefingForm({
      ...partyBriefingForm,
      topic,
      objective,
      requirements,
      include_watchlist: true,
      max_articles: 20,
    });
    if (!activeClientId) {
      setPartyBriefingStatus("Select or create a client first");
      return;
    }
    setPartyBriefingStatus("Preparing demo briefing...");
    try {
      const payload = {
        ...partyBriefingPayload(),
        topic,
        objective,
        requirements,
        include_watchlist: true,
        max_articles: 20,
      };
      const briefing = await api.partyBriefing(activeClientId, payload);
      setPartyBriefing(briefing);
      setPartyBriefingStatus("Demo briefing ready");
    } catch (error) {
      setPartyBriefingStatus(error instanceof Error ? error.message : "Could not prepare demo briefing");
    }
  }

  function inferWatchlistPayload(): Partial<WatchlistItemInput> {
    if (
      (watchlistForm.item_type === "entity" || watchlistForm.item_type === "opponent")
      && selectedEntity
    ) {
      return {
        label: watchlistForm.label || selectedEntity.name,
        value: watchlistForm.value || selectedEntity.canonical_name,
        entity_id: selectedEntity.id,
        source_id: null,
      };
    }
    if (watchlistForm.item_type === "source" && selectedSource) {
      return {
        label: watchlistForm.label || selectedSource.name,
        value: watchlistForm.value || selectedSource.url,
        entity_id: null,
        source_id: selectedSource.source_id,
      };
    }
    if (watchlistForm.item_type === "facebook_page" && selectedFacebookPage) {
      return {
        label: watchlistForm.label || selectedFacebookPage.name,
        value: watchlistForm.value || selectedFacebookPage.page_handle || selectedFacebookPage.url,
        facebook_page_url: selectedFacebookPage.url,
      };
    }
    return {};
  }

  if (!currentUser) {
    return <LoginScreen onLogin={handleLogin} />;
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">NI</div>
          <div>
            <h1>NewsIntel</h1>
            <p>
              {currentUser.role === "client"
                ? clientPersonaConfig(modeClient).title
                : currentUser.role === "admin"
                  ? "Platform control room"
                  : "Analyst console"}
            </p>
          </div>
        </div>

        <nav className="nav" aria-label="Primary">
          {navSections(currentUser).map((section, index) => (
            <div className="nav-group" key={section.label || `group-${index}`}>
              {section.label ? (
                <p className="nav-group-label">{section.label}</p>
              ) : null}
              {section.items.map((item) => {
                const Icon = item.icon;
                return (
                  <button
                    className={`nav-item ${view === item.id ? "is-active" : ""}`}
                    key={item.id}
                    onClick={() => setView(item.id)}
                    aria-current={view === item.id ? "page" : undefined}
                  >
                    <Icon size={18} />
                    <span>{navLabel(item.id, currentUser)}</span>
                  </button>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="api-card">
          <CircleDot className={apiOnline ? "ok" : "bad"} size={18} />
          <div>
            <p className="eyebrow">API</p>
            <strong>{apiOnline ? "Connected" : "Offline"}</strong>
          </div>
        </div>
        <div className="api-card">
          <ShieldCheck size={18} />
          <div>
            <p className="eyebrow">{currentUser.role}</p>
            <strong>{currentUser.name}</strong>
          </div>
        </div>
        <button className="nav-item" onClick={signOut}>
          <span>Sign out</span>
        </button>
        <div className="api-base">{API_BASE}</div>
      </aside>

      <main className="workspace">
        <header className="topbar">
          <div>
            <p className="eyebrow">{view === "overview" ? country?.name ?? "North Macedonia" : "News intelligence"}</p>
            <h2>{navLabel(view, currentUser)}</h2>
          </div>
          <div className="topbar-actions">
            {currentUser.role !== "client" ? (
              <>
                <form
                  className="search-shell"
                  role="search"
                  onSubmit={(event) => {
                    event.preventDefault();
                    setView("articles");
                  }}
                >
                  <Search size={17} aria-hidden="true" />
                  <input
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    type="search"
                    aria-label="Search people, topics, and articles"
                    placeholder="Person, topic, or article"
                  />
                  <button className="search-submit" type="submit" aria-label="Open search results" title="Open search results">
                    <ArrowRight size={17} />
                  </button>
                </form>
                <div className="search-hints" aria-label="Search examples">
                  {["makedonija", "Македонија", "vmro", "dui", "skopje"].map((example) => (
                    <button className="text-button" type="button" key={example} onClick={() => { setSearch(example); setView("articles"); }}>
                      {example}
                    </button>
                  ))}
                </div>
              </>
            ) : null}
            <button className="icon-button" onClick={refreshAll} aria-label="Refresh data" title="Refresh data">
              <RefreshCw size={18} />
            </button>
          </div>
        </header>
        {currentUser.role === "client" && !clientDash ? (
          <div className="workspace-loading-strip" role="status">
            <div>
              <p className="eyebrow">Private workspace</p>
              <strong>Loading intelligence for {currentUser.name}</strong>
            </div>
            <span>Checking mentions, sources, and permissions...</span>
          </div>
        ) : currentUser.role === "client" && isPoliticalFigureClient ? null : (
          <WorkspaceModeStrip user={currentUser} client={modeClient} />
        )}

        {view === "overview" ? (
          <section className="view">
            <DataFreshnessStrip status={schedulerStatusData} />
            <OperationsFreshnessPanel
              scheduler={schedulerStatusData}
              liveOps={liveOpsData}
              sourceHealth={sourceHealthData}
              articleQuality={articleQualityData}
              canRunScheduler={currentUser.role === "admin"}
            />
            {currentUser.role === "admin" ? (
              <PostIngestionCleanupPanel
                opsFixQueue={opsFixQueueData}
                articleQuality={articleQualityData}
                entityQuality={entityQualityData}
                sourceHealth={sourceHealthData}
                onSourceDrilldown={openSourceDrilldown}
              />
            ) : null}
            <div className="metric-grid">
              <Metric label="Articles" value={articles.data?.total ?? "-"} caption="local database" icon={Newspaper} />
              {/* Not entityData.length: that list is the entity SEARCH,
                  filtered by whatever is in the search box and capped at
                  sixty rows, so a platform total moved when an operator
                  typed. This count is every entity the platform can show. */}
              <Metric
                label="Entities"
                value={searchQualityData?.entity_count ?? "-"}
                caption="people, orgs, places"
                icon={UsersRound}
              />
              <Metric
                label="Sources"
                value={country?.source_count ?? "-"}
                caption={`configured; ${country?.feed_count ?? "-"} feeds`}
                icon={Globe2}
              />
              <Metric
                label="Alerts"
                value={alertData.filter((alert) => alert.is_active !== false).length}
                caption="active monitoring rules"
                icon={Bell}
                accent
              />
            </div>

            <div className="dashboard-grid">
              <Panel eyebrow="Demo Flow" title="Best Presentation Path" className="span-2">
                <div className="brief-grid">
                  <article className="brief-item">
                    <Search size={20} />
                    <strong>1. Search a topic</strong>
                    <p>Use bilingual search to open Topic Intelligence.</p>
                    <button className="text-button" type="button" onClick={() => { setSearch("makedonija"); setView("articles"); }}>
                      Search makedonija
                    </button>
                  </article>
                  <article className="brief-item">
                    <UsersRound size={20} />
                    <strong>2. Open entity dossier</strong>
                    <p>Show timeline, sentiment, sources, connected entities, copy/PDF.</p>
                    <button className="text-button" type="button" onClick={() => setView("entities")}>
                      Entities
                    </button>
                  </article>
                  <article className="brief-item">
                    <FileText size={20} />
                    <strong>3. Generate client brief</strong>
                    <p>Go to client mode, prepare a party briefing, then export PDF.</p>
                    <button className="text-button" type="button" onClick={() => { setClientTab("briefs"); setView("clients"); }}>
                      Client Briefs
                    </button>
                  </article>
                </div>
              </Panel>
              <Panel eyebrow="Intelligence" title="Analyst Brief" className="span-2">
                {dailyBriefData ? (
                  <div className="stack">
                    <h3>{dailyBriefData.headline}</h3>
                    <div className="brief-grid">
                      <article className="brief-item">
                        <Brain size={20} />
                        <strong>Risk {dailyBriefData.risk.score}/100</strong>
                        <p>{dailyBriefData.risk.drivers[0] || "No major risk drivers."}</p>
                      </article>
                      <article className="brief-item">
                        <CircleDot size={20} />
                        <strong>{dailyBriefData.validated_stories.length} validated stories</strong>
                        <p>{dailyBriefData.validated_stories[0]?.summary || "No validated story in the brief window."}</p>
                      </article>
                      <article className="brief-item">
                        <UsersRound size={20} />
                        <strong>{dailyBriefData.trending_entities[0]?.name || "No top entity"}</strong>
                        <p>{dailyBriefData.recommended_actions[0] || "Continue monitoring."}</p>
                      </article>
                    </div>
                    <div className="tag-row">
                      {dailyBriefData.recommended_actions.slice(0, 4).map((action) => (
                        <Pill key={action} tone="gold">{action}</Pill>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="brief-grid">
                    {brief.map((item) => {
                      const Icon = item.icon;
                      return (
                        <article className="brief-item" key={item.title}>
                          <Icon size={20} />
                          <strong>{item.title}</strong>
                          <p>{item.body}</p>
                        </article>
                      );
                    })}
                  </div>
                )}
              </Panel>

              <RiskPanel
                risk={politicalRiskData}
                title="Political Risk"
                onCreateAlert={createRiskAlert}
                alertStatus={riskAlertStatus}
              />

              <Panel eyebrow="Momentum" title="Trending Entities">
                <div className="stack">
                  {trendData.slice(0, 6).map((trend) => (
                    <TrendCard trend={trend} key={trend.entity_id} />
                  ))}
                </div>
              </Panel>

              <Panel
                eyebrow="Validation"
                title="Cross-Source Stories"
                action={currentUser?.role === "admin" || currentUser?.role === "analyst" ? (
                  <button className="text-button" type="button" onClick={rebuildStoryClusters}>
                    Rebuild
                  </button>
                ) : undefined}
              >
                <div className="stack">
                  {storyClusterData.length ? (
                    storyClusterData.slice(0, 5).map((cluster) => (
                      <article className="trend-card" key={cluster.id}>
                        <div>
                          <div className="card-meta">
                            <Pill tone={cluster.status === "validated" ? "green" : cluster.status === "multi_source" ? "gold" : "coral"}>
                              {cluster.status.replaceAll("_", " ")}
                            </Pill>
                            <Pill>{cluster.source_count} sources</Pill>
                            <Pill>{cluster.high_reliability_source_count} high trust</Pill>
                          </div>
                          <h3>{cluster.title}</h3>
                          <p>{cluster.summary}</p>
                          <div className="tag-row">
                            {cluster.sources.slice(0, 5).map((source) => (
                              <Pill key={`${cluster.id}-${source}`}>{source}</Pill>
                            ))}
                          </div>
                        </div>
                        <div className="trend-score">{cluster.article_count}</div>
                      </article>
                    ))
                  ) : (
                    <div className="empty-state">No story clusters built yet. Rebuild after ingestion to see validation signals.</div>
                  )}
                </div>
              </Panel>

              <Panel eyebrow="Coverage" title="Categories">
                <CategoryBars categories={categoryData} />
              </Panel>

              <Panel eyebrow="Narratives" title="Political Narratives">
                <div className="stack">
                  {narrativeData.length ? (
                    narrativeData.slice(0, 5).map((narrative) => (
                      <NarrativeCard narrative={narrative} key={narrative.narrative} />
                    ))
                  ) : (
                    <div className="empty-state">No narrative signals yet.</div>
                  )}
                </div>
              </Panel>

              <Panel
                eyebrow="Timeline"
                title={`Daily Coverage by ${dateBasis}`}
                className="span-2"
                action={
                  <select className="compact-select" value={dateBasis} onChange={(event) => setDateBasis(event.target.value)}>
                    <option value="published">Published date</option>
                    <option value="fetched">Fetched date</option>
                    <option value="ingested">Ingested date</option>
                  </select>
                }
              >
                <ResponsiveContainer width="100%" height={260}>
                  <LineChart data={timelineData}>
                    <CartesianGrid stroke={GRID} vertical={false} />
                    <XAxis dataKey="date" tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
                    <YAxis width={34} tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
                    <Tooltip />
                    <Line type="monotone" dataKey="article_count" stroke={SERIES[0]} strokeWidth={2} dot />
                    <Line type="monotone" dataKey="source_count" stroke={SERIES[1]} strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </Panel>

              <Panel eyebrow="Sources" title="Source Coverage">
                <div className="source-list compact-source">
                  {sourceData.slice(0, 5).map((source) => (
                    <SourceCard source={source} key={source.source_id} />
                  ))}
                </div>
              </Panel>

              <Panel eyebrow="Latest" title="Recent Articles" className="span-2">
                <div className="article-list compact">
                  {articleData.slice(0, 6).map((article) => (
                    <ArticleCard article={article} key={article.id} onInspect={setSelectedArticle} />
                  ))}
                </div>
              </Panel>
            </div>
          </section>
        ) : null}

        {view === "demo" ? (
          <section className="view">
            {staffAccess ? (
              <PilotReadinessRibbon
                scheduler={schedulerStatusData}
                sourceHealth={sourceHealthData}
                articleQuality={articleQualityData}
                intelligenceQA={intelligenceQAData}
              />
            ) : null}
            <div className="metric-grid">
              <Metric label="Risk" value={politicalRiskData?.score ?? "-"} caption={politicalRiskData?.level ?? "loading"} icon={ShieldCheck} accent />
              <Metric label="Fresh Articles" value={articles.data?.total ?? "-"} caption="stored coverage" icon={Newspaper} />
              <Metric label="Validated Stories" value={storyClusterData.filter((cluster) => cluster.status === "validated").length} caption="cross-source" icon={CircleDot} />
              <Metric label="Client Signals" value={clientDash?.risk_items.length ?? 0} caption="watchlist risks" icon={Bell} />
            </div>

            <div className="dashboard-grid">
              <WarRoomOpsCommand
                launchChecklistData={launchChecklistData}
                schedulerStatusData={schedulerStatusData}
                sourceHealthData={sourceHealthData}
                backupData={backupData}
                clientBriefReadinessData={clientBriefReadinessData}
                alertData={alertData}
                onPreflightResult={setSelectedScraperPreflight}
                onOpenAdmin={() => setView("admin")}
              />

              <WarRoomIntelligenceQA intelligenceQAData={intelligenceQAData} />

              <WarRoomGateChecks launchChecklistData={launchChecklistData} />

              <WarRoomRunbook
                onOpenSearch={() => { setSearch("makedonija"); setView("articles"); }}
                onOpenView={setView}
                onOpenBriefs={() => { setClientTab("briefs"); setView("clients"); }}
              />

              <WarRoomExecutiveBrief
                dailyBriefData={dailyBriefData}
                politicalRiskData={politicalRiskData}
                storyClusterData={storyClusterData}
                clientDash={clientDash}
              />

              <WarRoomSpreadRadar storySpreadData={storySpreadData} onSelectCluster={setSelectedStoryCluster} />

              <RiskPanel
                risk={politicalRiskData}
                title="Country Risk"
                onCreateAlert={createRiskAlert}
                alertStatus={riskAlertStatus}
              />

              <WarRoomSourceHealth
                sourceHealthData={sourceHealthData}
                onSetUpDigest={prefillSubscriptionFromClient}
              />

              <WarRoomReliability sourceReliabilityData={sourceReliabilityData} />

              <WarRoomSchedulerStatus schedulerStatusData={schedulerStatusData} />

              <WarRoomWatchlistRisks
                clientDash={clientDash}
                activeClientId={activeClientId}
                userEmail={currentUser?.email || "admin@newsintel.local"}
                onOpenResponsePack={openResponsePack}
              />

              <WarRoomMorningBrief dailyBriefData={dailyBriefData} articleTotal={articles.data?.total} />

              <Panel eyebrow="Press Conference" title="Party Briefing" className="span-2">
                <form className="admin-form" onSubmit={preparePartyBriefing}>
                  <div className="form-grid">
                    <label>
                      Topic
                      <input
                        value={partyBriefingForm.topic}
                        onChange={(event) => setPartyBriefingForm({ ...partyBriefingForm, topic: event.target.value })}
                        placeholder="e.g. judiciary, EU path, energy prices"
                        required
                      />
                    </label>
                    <label>
                      Objective
                      <input
                        value={partyBriefingForm.objective}
                        onChange={(event) => setPartyBriefingForm({ ...partyBriefingForm, objective: event.target.value })}
                        placeholder="What should the press conference achieve?"
                      />
                    </label>
                  </div>
                  <label>
                    Requirements
                    <textarea
                      value={partyBriefingForm.requirements}
                      onChange={(event) => setPartyBriefingForm({ ...partyBriefingForm, requirements: event.target.value })}
                      placeholder="Facts, claims, opponents, dates, or legal angle to check"
                    />
                  </label>
                  <button className="primary-button" type="submit">Prepare Briefing</button>
                  {partyBriefingStatus ? <p className="muted">{partyBriefingStatus}</p> : null}
                </form>
                {partyBriefing ? (
                  <div className="briefing-result">
                    <BriefingReadinessPanel briefing={partyBriefing} />
                    <EvidenceStandingPanel briefing={partyBriefing} />
                    <PartyBriefingStrategyPanel briefing={partyBriefing} />
                    <div className="drawer-section">
                      <p className="eyebrow">Generated Briefing</p>
                      <h3>{partyBriefing.coverage_summary}</h3>
                      <div className="brief-grid">
                        {partyBriefing.suggested_talking_points.slice(0, 3).map((point) => (
                          <article className="brief-item" key={point}>
                            <FileText size={20} />
                            <p>{point}</p>
                          </article>
                        ))}
                      </div>
                    </div>
                    <PressConferenceDrafts briefing={partyBriefing} />
                    <PressQuestionPanel briefing={partyBriefing} />
                  </div>
                ) : null}
              </Panel>

              <WarRoomTopStories storyClusterData={storyClusterData} />
            </div>
          </section>
        ) : null}

        {view === "admin" ? (
          <section className="view">
            {currentUser.role === "admin" ? (
            <div className="admin-grid">
              <SectionNav sections={ADMIN_SECTIONS} />
              <SectionHeading title="Today's work" detail="What needs a person before anything else." />

              <AdminLaunchChecklist launchChecklistData={launchChecklistData} />


              <AdminFixQueue
                opsFixQueueData={opsFixQueueData}
                onSourceDrilldown={openSourceDrilldown}
                onEntityHide={hideEntity}
              />


              <PostIngestionCleanupPanel
                opsFixQueue={opsFixQueueData}
                articleQuality={articleQualityData}
                entityQuality={entityQualityData}
                sourceHealth={sourceHealthData}
                onSourceDrilldown={openSourceDrilldown}
              />


              <AdminAttackReview />

              <SectionHeading title="Ingestion" detail="Whether coverage is arriving, and from where." />

              <Panel
                eyebrow="Scrapers"
                title="Ingestion Health"
                action={<Pill tone={sourceHealthData?.run?.status === "completed" ? "green" : "gold"}>
                  {sourceHealthData?.run?.status || "no run"}
                </Pill>}
              >
                {sourceHealthData?.run ? (
                  <>
                    <div className="metric-grid compact-metrics">
                      <Metric label="Sources" value={sourceHealthData.run.total_sources} caption="configured" icon={Globe2} />
                      <Metric label="Raw" value={sourceHealthData.run.total_raw} caption="last run" icon={Newspaper} />
                      <Metric label="New" value={sourceHealthData.run.total_new} caption="saved" icon={Activity} />
                      <Metric label="Dupes" value={sourceHealthData.run.total_duplicate + sourceHealthData.run.total_duplicate_fuzzy} caption="skipped" icon={CircleDot} />
                    </div>
                    {sourceHealthData.summary ? (
                      <div className="ops-summary">
                        <div className="tag-row">
                          <Pill tone="green">{sourceHealthData.summary.healthy_count} healthy</Pill>
                          <Pill tone="gold">{sourceHealthData.summary.caught_up_count} caught up</Pill>
                          <Pill>{sourceHealthData.summary.rss_only_count} RSS only</Pill>
                          <Pill tone={sourceHealthData.summary.attention_count ? "coral" : "green"}>
                            {sourceHealthData.summary.attention_count} need attention
                          </Pill>
                          {sourceHealthData.summary.latest_run_age_minutes !== null && sourceHealthData.summary.latest_run_age_minutes !== undefined ? (
                            <Pill>{sourceHealthData.summary.latest_run_age_minutes} min old</Pill>
                          ) : null}
                        </div>
                        <div className="stack">
                          {sourceHealthData.summary.recommendations.map((item) => (
                            <p className="muted" key={item}>{item}</p>
                          ))}
                        </div>
                        <div className="tag-row">
                          <button className="primary-button" type="button" onClick={runIngestionNow}>
                            Run Ingestion Now
                          </button>
                          <button className="text-button" type="button" onClick={processQueueNow}>
                            Process Saved Queue
                          </button>
                        </div>
                        {opsStatus ? <p className="muted">{opsStatus}</p> : null}
                      </div>
                    ) : null}
                    <div className="source-list">
                      {sourceHealthData.sources.map((source) => (
                        <article className="source-card" key={source.id}>
                          <div className="source-main">
                            <div>
                              <div className="card-meta">
                                <Pill tone={source.status === "healthy" ? "green" : source.status === "degraded" || source.status === "rss_only" ? "gold" : "coral"}>
                                  {source.status.replaceAll("_", " ")}
                                </Pill>
                                <Pill>{source.source_type}</Pill>
                                {source.scraper_enabled ? <Pill tone="green">scraper</Pill> : null}
                                {source.rss_enabled ? <Pill>rss</Pill> : null}
                                {source.stopped_early ? <Pill tone="gold">caught up</Pill> : null}
                              </div>
                              {source.source_url ? (
                                <a href={source.source_url} target="_blank" rel="noreferrer">{source.source_name}</a>
                              ) : (
                                <strong>{source.source_name}</strong>
                              )}
                              <p>
                                Links {source.discovered_urls} / checked {source.checked_count} of {source.raw_count} / scraped {source.scraped_count} / RSS {source.rss_count} / new {source.new_count} / dupes {source.duplicate_count + source.duplicate_fuzzy_count}
                                {source.stopped_early ? ` / stopped after ${source.duplicate_streak} consecutive dupes` : ""}
                              </p>
                              {source.error_sample ? <p className="limit-warning">{source.error_sample}</p> : null}
                            </div>
                            <strong>{source.raw_count}</strong>
                          </div>
                          <div className="tag-row">
                            <button className="text-button" type="button" onClick={() => openSourceDrilldown(source.source_name)}>
                              View Failure Detail
                            </button>
                            {sourceData.find((item) => item.name === source.source_name) ? (
                              <button
                                className="text-button"
                                type="button"
                                onClick={() => {
                                  const configured = sourceData.find((item) => item.name === source.source_name);
                                  if (configured) editSource(configured.source_id, { is_active: !configured.is_active });
                                }}
                              >
                                {sourceData.find((item) => item.name === source.source_name)?.is_active ? "Disable Source" : "Enable Source"}
                              </button>
                            ) : null}
                            {sourceData.find((item) => item.name === source.source_name)?.source_id ? (
                              <button
                                className="text-button"
                                type="button"
                                onClick={() => {
                                  const configured = sourceData.find((item) => item.name === source.source_name);
                                  if (configured) runSourcePreflight(configured.source_id);
                                }}
                              >
                                Run Preflight
                              </button>
                            ) : null}
                          </div>
                        </article>
                      ))}
                    </div>
                    {ingestionRunData.length ? (
                      <div className="tag-row">
                        {ingestionRunData.map((run) => (
                          <Pill key={run.id} tone={run.status === "completed" ? "green" : "gold"}>
                            #{run.id} {dateLabel(run.finished_at || run.started_at)} / {run.total_new} new
                          </Pill>
                        ))}
                      </div>
                    ) : null}
                  </>
                ) : (
                  <div className="empty-state">No ingestion run recorded yet. Run scripts/ingest.py to populate source health.</div>
                )}
              </Panel>


              <AdminLiveOps liveOpsData={liveOpsData} onSourceDrilldown={openSourceDrilldown} />


              <AdminSchedulerControl schedulerStatusData={schedulerStatusData} />


              <AdminIngestionTimeline ingestionRunData={ingestionRunData} />


              <AdminSourceConfig
                sourceData={sourceData}
                sourceConfigValidationData={sourceConfigValidationData}
                scraperPreflightStatus={scraperPreflightStatus}
                onSourceDrilldown={openSourceDrilldown}
                onRunSourcePreflight={runSourcePreflight}
              />


              <AdminFacebookPages onInspectArticle={setSelectedArticle} />

              <SectionHeading title="Data quality" detail="Whether what arrived is usable." />


              <AdminEntityReview entityQualityData={entityQualityData} entityData={entityData} />


              <AdminArticleAudit articleQualityData={articleQualityData} />


              <AdminSearchQuality searchQualityData={searchQualityData} onTestSearch={setSearch} />


              <AdminSearchIndexNotes
                articleTotal={articles.data?.total}
                entityCount={entityData.length}
                onTestSearch={setSearch}
              />

              <SectionHeading title="Platform" detail="Accounts, legal references, and recovery." />


              <AdminBriefReadiness clientBriefReadinessData={clientBriefReadinessData} />


              <AdminUsers />


              <AdminLegalLibrary />


              <AdminBackups backupData={backupData} />
            </div>
            ) : (
              <div className="empty-state">Admin role required.</div>
            )}
          </section>
        ) : null}

        {view === "clients" ? (
          <section className="view">
            {staffAccess ? (
              <PersonaSwitcher clients={clientData} activeClientId={activeClientId} onSelect={setSelectedClientId} />
            ) : null}
            {staffAccess ? (
              <PilotReadinessRibbon
                scheduler={schedulerStatusData}
                sourceHealth={sourceHealthData}
                articleQuality={articleQualityData}
                intelligenceQA={intelligenceQAData}
              />
            ) : null}
            <div className="client-layout">
              {staffAccess ? (
              <div className="client-sidebar">
                <Panel eyebrow="Setup" title="Create Client" className="flush">
                  <form className="admin-form" onSubmit={saveClient}>
                    <label>
                      Client name
                      <input
                        value={clientForm.name}
                        onChange={(event) => setClientForm({ ...clientForm, name: event.target.value })}
                        placeholder="Political figure, party, agency"
                        required
                      />
                    </label>
                    <label>
                      Email
                      <input
                        value={clientForm.email}
                        onChange={(event) => setClientForm({ ...clientForm, email: event.target.value })}
                        placeholder="optional"
                      />
                    </label>
                    <label>
                      Client type
                      <select
                        value={clientForm.client_type}
                        onChange={(event) => setClientForm({ ...clientForm, client_type: event.target.value })}
                      >
                        <option value="political_figure">Political figure</option>
                        <option value="political_party">Political party</option>
                        <option value="pr_agency">PR agency</option>
                        <option value="journalist">Journalist</option>
                        <option value="media_analyst">Media analyst</option>
                        <option value="business_risk">Business risk</option>
                        <option value="diaspora">Diaspora</option>
                      </select>
                    </label>
                    <div className="form-grid">
                      <label>
                        Plan
                        <select
                          value={clientForm.plan}
                          onChange={(event) => setClientForm({ ...clientForm, plan: event.target.value })}
                        >
                          <option value="basic">Basic</option>
                          <option value="pro">Pro</option>
                          <option value="political_defense">Political Defense</option>
                          <option value="campaign">Campaign</option>
                          <option value="enterprise">Enterprise</option>
                        </select>
                      </label>
                      <label>
                        Language
                        <select
                          value={clientForm.language}
                          onChange={(event) => setClientForm({ ...clientForm, language: event.target.value })}
                        >
                          <option value="mk">Macedonian</option>
                          <option value="sq">Albanian</option>
                          <option value="en">English</option>
                        </select>
                      </label>
                    </div>
                    <button className="primary-button" type="submit">Create Client</button>
                    {clientSaveStatus ? <p className="muted">{clientSaveStatus}</p> : null}
                  </form>
                </Panel>

                <Panel eyebrow="Accounts" title="Client Personas" className="flush">
                  <div className="client-list">
                    {clientData.length ? (
                      clientData.map((client) => (
                        <ClientCard
                          client={client}
                          key={client.id}
                          selected={activeClientId === client.id}
                          onSelect={setSelectedClientId}
                        />
                      ))
                    ) : (
                      <div className="empty-state">No client personas yet.</div>
                    )}
                  </div>
                </Panel>
              </div>
              ) : null}

              <div className="client-dashboard">
                {staffAccess ? <DataFreshnessStrip status={schedulerStatusData} /> : null}
                {staffAccess && clientTab === "setup" ? (
                <Panel eyebrow="Watchlist" title="Add Tracked Interest">
                  <form className="admin-form" onSubmit={saveWatchlistItem}>
                    <div className="form-grid">
                      <label>
                        Type
                        <select
                          value={watchlistForm.item_type}
                          onChange={(event) => updateWatchlistType(event.target.value)}
                        >
                          <option value="entity">Political figure / entity</option>
                          <option value="opponent">Opponent</option>
                          <option value="keyword">Keyword</option>
                          <option value="topic">Topic</option>
                          <option value="facebook_page">Facebook page</option>
                          <option value="source">News/media source</option>
                        </select>
                      </label>
                      <label>
                        Priority
                        <select
                          value={watchlistForm.priority}
                          onChange={(event) => setWatchlistForm({ ...watchlistForm, priority: Number(event.target.value) })}
                        >
                          <option value={1}>Critical</option>
                          <option value={2}>High</option>
                          <option value={3}>Normal</option>
                          <option value={4}>Low</option>
                          <option value={5}>Archive</option>
                        </select>
                      </label>
                    </div>
                    {watchlistForm.item_type === "entity" || watchlistForm.item_type === "opponent" ? (
                      <label>
                        Pick existing entity
                        <select
                          value={entityPicker}
                          onChange={(event) => {
                            const next = event.target.value;
                            const entity = entityData.find((item) => String(item.id) === next);
                            setEntityPicker(next);
                            if (entity) {
                              setWatchlistForm({
                                ...watchlistForm,
                                label: entity.name,
                                value: entity.canonical_name,
                                entity_id: entity.id,
                              });
                            }
                          }}
                        >
                          <option value="">Manual entry</option>
                          {entityData.slice(0, 80).map((entity) => (
                            <option value={entity.id} key={entity.id}>
                              {entity.name} · {entity.entity_type} · {entity.total_mentions}
                            </option>
                          ))}
                        </select>
                      </label>
                    ) : null}
                    {watchlistForm.item_type === "source" ? (
                      <label>
                        Pick media/source
                        <select
                          value={sourcePicker}
                          onChange={(event) => {
                            const next = event.target.value;
                            const source = sourceData.find((item) => String(item.source_id) === next);
                            setSourcePicker(next);
                            if (source) {
                              setWatchlistForm({
                                ...watchlistForm,
                                label: source.name,
                                value: source.url,
                                source_id: source.source_id,
                              });
                            }
                          }}
                        >
                          <option value="">Manual entry</option>
                          {sourceData.map((source) => (
                            <option value={source.source_id} key={source.source_id}>
                              {source.name} · {source.source_type} · {source.article_count}
                            </option>
                          ))}
                        </select>
                      </label>
                    ) : null}
                    {watchlistForm.item_type === "facebook_page" ? (
                      <label>
                        Pick Facebook page
                        <select
                          value={facebookPicker}
                          onChange={(event) => {
                            const next = event.target.value;
                            const page = facebookPageData.find((item) => String(item.id) === next);
                            setFacebookPicker(next);
                            if (page) {
                              setWatchlistForm({
                                ...watchlistForm,
                                label: page.name,
                                value: page.page_handle || page.url,
                                facebook_page_url: page.url,
                              });
                            }
                          }}
                        >
                          <option value="">Manual entry</option>
                          {facebookPageData.map((page) => (
                            <option value={page.id} key={page.id}>
                              {page.name} · {page.monitor_type}
                            </option>
                          ))}
                        </select>
                      </label>
                    ) : null}
                    <div className="form-grid">
                      <label>
                        Label
                        <input
                          value={watchlistForm.label}
                          onChange={(event) => setWatchlistForm({ ...watchlistForm, label: event.target.value })}
                          placeholder="Display name"
                          required
                        />
                      </label>
                      <label>
                        Value
                        <input
                          value={watchlistForm.value}
                          onChange={(event) => setWatchlistForm({ ...watchlistForm, value: event.target.value })}
                          placeholder="name, keyword, handle, source"
                          required
                        />
                      </label>
                    </div>
                    <div className="form-grid">
                      <label>
                        Entity ID
                        <input
                          type="number"
                          value={watchlistForm.entity_id || ""}
                          onChange={(event) => setWatchlistForm({ ...watchlistForm, entity_id: event.target.value ? Number(event.target.value) : null })}
                          placeholder="optional"
                          disabled={Boolean(entityPicker)}
                        />
                      </label>
                      <label>
                        Source ID
                        <input
                          type="number"
                          value={watchlistForm.source_id || ""}
                          onChange={(event) => setWatchlistForm({ ...watchlistForm, source_id: event.target.value ? Number(event.target.value) : null })}
                          placeholder="optional"
                          disabled={Boolean(sourcePicker)}
                        />
                      </label>
                    </div>
                    <label>
                      Facebook page URL
                      <input
                        value={watchlistForm.facebook_page_url}
                        onChange={(event) => setWatchlistForm({ ...watchlistForm, facebook_page_url: event.target.value })}
                        placeholder="optional, for Facebook page tracking"
                      />
                    </label>
                    <label>
                      Notes
                      <input
                        value={watchlistForm.notes}
                        onChange={(event) => setWatchlistForm({ ...watchlistForm, notes: event.target.value })}
                        placeholder="why this matters"
                      />
                    </label>
                    <button className="primary-button" type="submit">Add To Watchlist</button>
                    {watchlistSaveStatus ? <p className="muted">{watchlistSaveStatus}</p> : null}
                  </form>
                </Panel>
                ) : null}

                {!clientDash ? (
                  <Panel eyebrow="Secure Workspace" title="Preparing your personalized intelligence">
                    <div className="workspace-loading-body" role="status">
                      <RefreshCw size={20} />
                      <p>Loading only the mentions, risks, cases, and sources permitted for this account.</p>
                    </div>
                  </Panel>
                ) : (
                <>
                <div className="client-context-bar" aria-label="Dashboard coverage window">
                  <div>
                    <span>Coverage window</span>
                    <strong>{clientWindowDays === 7 ? "Last week" : clientWindowDays === 30 ? "Last 30 days" : "Last 90 days"}</strong>
                  </div>
                  <div className="window-selector" role="group" aria-label="Choose coverage period">
                    {([7, 30, 90] as const).map((days) => (
                      <button
                        className={clientWindowDays === days ? "is-active" : ""}
                        key={days}
                        type="button"
                        aria-pressed={clientWindowDays === days}
                        onClick={() => setClientWindowDays(days)}
                      >
                        {days === 7 ? "7 days" : days === 30 ? "30 days" : "90 days"}
                      </button>
                    ))}
                  </div>
                </div>
                {!isPoliticalFigureClient ? (
                <div className="metric-grid compact-metrics">
                  <Metric
                    label={clientMetricLabels(clientDash?.client, clientWindowDays)[0].label}
                    value={clientDash?.metrics.watchlist_items ?? "-"}
                    caption={clientMetricLabels(clientDash?.client, clientWindowDays)[0].caption}
                    icon={ShieldCheck}
                  />
                  <Metric
                    label={clientMetricLabels(clientDash?.client, clientWindowDays)[1].label}
                    value={clientDash?.metrics.matched_articles ?? "-"}
                    caption={clientMetricLabels(clientDash?.client, clientWindowDays)[1].caption}
                    icon={Newspaper}
                    previous={clientDash?.metrics.previous_matched_articles as number | undefined}
                  />
                  <Metric
                    label={clientMetricLabels(clientDash?.client, clientWindowDays)[2].label}
                    /* Items that need action, not every watchlist item
                       with any coverage at all: this tile is captioned
                       "needs action" / "needs review", and binding it to
                       risk_items counted a neutral policy story and a
                       tracked opponent among the things on fire. */
                    value={clientDash?.metrics.high_risk_items ?? "-"}
                    caption={clientMetricLabels(clientDash?.client, clientWindowDays)[2].caption}
                    icon={Bell}
                    accent
                  />
                  <Metric
                    label={clientMetricLabels(clientDash?.client, clientWindowDays)[3].label}
                    value={incidentData.length}
                    caption={clientMetricLabels(clientDash?.client, clientWindowDays)[3].caption}
                    icon={BookOpenText}
                  />
                </div>
                ) : null}

                <div className={`client-tabbar ${isPoliticalFigureClient ? "figure-tabs" : ""}`}>
                  {visibleClientTabs.map(({ id, label, detail }) => (
                    <button
                      className={`client-tab ${clientTab === id ? "is-active" : ""}`}
                      key={id}
                      type="button"
                      onClick={() => setClientTab(id)}
                    >
                      <strong>{label}</strong>
                      <span>{detail}</span>
                    </button>
                  ))}
                </div>

                {isPoliticalFigureClient ? (
                  <PoliticalFigureWorkspace
                    components={workspaceComponents}
                    dateLabel={dateLabel}
                    clientDash={clientDash}
                    changes={attackChanges.data}
                    selectedTab={clientTab}
                    incidents={incidentData}
                    status={[responsePackStatus, timelineStatus, incidentSaveStatus, watchlistAlertStatus].filter(Boolean).join(" ")}
                    onSelectTab={setClientTab}
                    onResponsePack={openResponsePack}
                    onTimeline={openAttackTimeline}
                    onSaveCase={saveRiskItemAsIncident}
                    onCreateAlert={createWatchlistAlert}
                    onInspectArticle={setSelectedArticle}
                    chatQuestion={clientChatQuestion}
                    chatAnswer={clientChatAnswer}
                    chatStatus={clientChatStatus}
                    onChatQuestionChange={setClientChatQuestion}
                    onAskChat={askClientChat}
                    onNewChat={startNewClientChat}
                  />
                ) : (
                  <ClientPersonaWorkspace
                    components={workspaceComponents}
                    dateLabel={dateLabel}
                    clientDash={clientDash}
                    selectedTab={clientTab}
                    incidents={incidentData}
                    savedBriefings={savedBriefingData}
                    savedTopics={savedTopicData}
                    dailyBrief={clientDailyBriefData}
                    triage={agencyTriage.data}
                    verification={verificationDesk.data}
                    status={[responsePackStatus, timelineStatus, incidentSaveStatus, watchlistAlertStatus].filter(Boolean).join(" ")}
                    chatQuestion={clientChatQuestion}
                    chatAnswer={clientChatAnswer}
                    chatStatus={clientChatStatus}
                    onChatQuestionChange={setClientChatQuestion}
                    onAskChat={askClientChat}
                    onNewChat={startNewClientChat}
                    onSelectTab={setClientTab}
                    onResponsePack={openResponsePack}
                    onTimeline={openAttackTimeline}
                    onSaveCase={saveRiskItemAsIncident}
                    onCreateAlert={createWatchlistAlert}
                    onInspectArticle={setSelectedArticle}
                    onDemoBriefing={generateDemoBriefing}
                  />

                )}

                </>
                )}

              </div>
            </div>
          </section>
        ) : null}

        {view === "articles" ? (
          <section className="view">
            <div className="saved-search-toolbar">
              <div className="saved-search-heading">
                <BookmarkPlus size={20} />
                <div>
                  <strong>Saved searches</strong>
                  <p>Keep a reusable query with its dates, sources, language, entity, reliability, and sentiment filters.</p>
                </div>
              </div>
              <form className="saved-search-form" onSubmit={saveCurrentSearch}>
                <input
                  value={savedSearchName}
                  onChange={(event) => setSavedSearchName(event.target.value)}
                  placeholder={search.trim() || "Name this search"}
                  aria-label="Saved search name"
                />
                <button className="primary-button" type="submit">
                  <BookmarkPlus size={16} />
                  Save current search
                </button>
              </form>
              {savedSearchData.length ? (
                <div className="saved-search-list" aria-label="Your saved searches">
                  {savedSearchData.map((item) => (
                    <div className="saved-search-item" key={item.id}>
                      <button className="saved-search-open" type="button" onClick={() => applySavedSearch(item)}>
                        <strong>{item.title}</strong>
                        <span>{item.query || "Filtered article search"}</span>
                      </button>
                      <button className="icon-button compact-icon" type="button" onClick={() => removeSavedSearch(item.id)} aria-label={`Delete ${item.title}`} title="Delete saved search">
                        <Trash2 size={15} />
                      </button>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="saved-search-empty">No saved searches yet.</p>
              )}
              {savedSearchStatus ? <p className="saved-search-status" role="status">{savedSearchStatus}</p> : null}
            </div>
            <div className="filter-row">
              <select value={dateBasis} onChange={(event) => setDateBasis(event.target.value)}>
                <option value="published">Published date</option>
                <option value="fetched">Fetched date</option>
                <option value="ingested">Ingested date</option>
              </select>
              <label className="date-input">
                From
                <input type="date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)} />
              </label>
              <label className="date-input">
                To
                <input type="date" value={dateTo} onChange={(event) => setDateTo(event.target.value)} />
              </label>
              <select value={category} onChange={(event) => setCategory(event.target.value)}>
                <option value="">All categories</option>
                {categoryData.map((item) => (
                  <option value={item.category} key={item.category}>
                    {item.category}
                  </option>
                ))}
              </select>
              <select value={language} onChange={(event) => setLanguage(event.target.value)}>
                <option value="">All languages</option>
                <option value="mk">Macedonian</option>
                <option value="en">English</option>
                <option value="sq">Albanian</option>
              </select>
              <select value={articleSourceId} onChange={(event) => setArticleSourceId(event.target.value)}>
                <option value="">All sources</option>
                {sourceData.map((source) => (
                  <option value={source.source_id} key={`article-source-${source.source_id}`}>
                    {source.name}
                  </option>
                ))}
              </select>
              <select value={articleEntityId} onChange={(event) => setArticleEntityId(event.target.value)}>
                <option value="">Any entity</option>
                {entityData.slice(0, 80).map((entity) => (
                  <option value={entity.id} key={`article-entity-${entity.id}`}>
                    {entity.name}
                  </option>
                ))}
              </select>
              <select value={articleSourceType} onChange={(event) => setArticleSourceType(event.target.value)}>
                <option value="">All source types</option>
                <option value="news">News</option>
                <option value="wire">Wire</option>
                <option value="government">Government</option>
                <option value="social_media">Social media</option>
                <option value="blog">Blog</option>
              </select>
              <select value={minReliability} onChange={(event) => setMinReliability(event.target.value)}>
                <option value="">Any reliability</option>
                <option value="0.8">80%+</option>
                <option value="0.6">60%+</option>
                <option value="0.4">40%+</option>
              </select>
              <select value={sentimentFilter} onChange={(event) => setSentimentFilter(event.target.value)}>
                <option value="">Any sentiment</option>
                <option value="negative">Negative</option>
                <option value="neutral">Neutral</option>
                <option value="positive">Positive</option>
              </select>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={exactPhrase}
                  onChange={(event) => setExactPhrase(event.target.checked)}
                />
                Exact phrase
              </label>
              <button
                className="text-button"
                type="button"
                onClick={() => {
                  setCategory("");
                  setLanguage("");
                  setArticleSourceId("");
                  setArticleEntityId("");
                  setArticleSourceType("");
                  setMinReliability("");
                  setSentimentFilter("");
                  setExactPhrase(false);
                  setDateFrom("");
                  setDateTo("");
                }}
              >
                Clear Filters
              </button>
            </div>
            {topicBriefingData ? (
              <Panel
                eyebrow="Topic Intelligence"
                title={topicBriefingData.headline}
                action={
                  <div className="tag-row">
                    <Pill tone={topicBriefingData.validation_status === "validated" ? "green" : topicBriefingData.validation_status === "multi_source" ? "gold" : "coral"}>
                      {topicBriefingData.validation_status.replaceAll("_", " ")}
                    </Pill>
                    {activeClientId ? (
                      <button className="text-button" type="button" onClick={saveTopicBriefing}>
                        Save Topic
                      </button>
                    ) : null}
                  </div>
                }
              >
                <div className="stack">
                  <p>{topicBriefingData.summary}</p>
                  <div className="brief-grid">
                    <div className="brief-item">
                      <strong>{topicBriefingData.article_count}</strong>
                      <p>matched articles</p>
                    </div>
                    <div className="brief-item">
                      <strong>{topicBriefingData.source_count}</strong>
                      <p>sources reporting</p>
                    </div>
                    <div className="brief-item">
                      <strong>{topicBriefingData.top_entities.length}</strong>
                      <p>connected entities</p>
                    </div>
                  </div>
                  {topicBriefingData.timeline.length ? (
                    <div className="mini-chart">
                      <p className="eyebrow">Coverage Timeline</p>
                      <ResponsiveContainer width="100%" height={190}>
                        <BarChart data={topicBriefingData.timeline}>
                          <CartesianGrid stroke={GRID} vertical={false} />
                          <XAxis dataKey="date" tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
                          <YAxis width={30} tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
                          <Tooltip />
                          <Bar dataKey="article_count" fill={SERIES[0]} radius={[4, 4, 0, 0]} maxBarSize={24} />
                          <Bar dataKey="source_count" fill={SERIES[1]} radius={[4, 4, 0, 0]} maxBarSize={24} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  ) : null}
                  <div className="related-strip">
                    <p className="eyebrow">Top Sources</p>
                    <div className="tag-row">
                      {topicBriefingData.source_coverage.slice(0, 8).map((source) => (
                        <Pill key={source.source_name}>{source.source_name} - {source.article_count}</Pill>
                      ))}
                    </div>
                  </div>
                  <div className="related-strip">
                    <p className="eyebrow">Connected Entities</p>
                    <div className="tag-row">
                      {topicBriefingData.top_entities.slice(0, 8).map((entity) => (
                        <Pill key={entity.entity_id} tone="gold">{entity.name} - {entity.article_count}</Pill>
                      ))}
                    </div>
                  </div>
                  <div className="related-strip">
                    <p className="eyebrow">Verification Notes</p>
                    <ul className="response-list">
                      {topicBriefingData.recommended_actions.map((action) => (
                        <li key={action}>{action}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              </Panel>
            ) : search.trim().length >= 2 && topicBriefing.isLoading ? (
              <Panel eyebrow="Topic Intelligence" title="Building topic view">
                <div className="empty-state">Checking dates, sources, and connected entities...</div>
              </Panel>
            ) : null}
            <div className="article-list">
              {articleData.map((article) => (
                <ArticleCard article={article} key={article.id} onInspect={setSelectedArticle} />
              ))}
            </div>
          </section>
        ) : null}

        {view === "entities" ? (
          <section className="view">
            <div className="filter-row">
              <select value={entityType} onChange={(event) => setEntityType(event.target.value)}>
                <option value="">All entity types</option>
                <option value="person">People</option>
                <option value="organization">Organizations</option>
                <option value="location">Locations</option>
              </select>
            </div>
            <div className="entity-layout">
              <Panel eyebrow="Directory" title="Entities" className="flush">
                <EntityRows entities={entityData} selectedId={selectedEntityId} onSelect={setSelectedEntityId} />
              </Panel>
              <EntityDetailPanel
                selectedId={selectedEntityId}
                activeClientId={activeClientId}
                currentUser={currentUser}
                staffAccess={staffAccess}
              />
            </div>
          </section>
        ) : null}

        {view === "sources" ? (
          <section className="view">
            <div className="source-grid">
              {sourceData.length ? (
                sourceData.map((source) => <SourceCard source={source} key={source.source_id} />)
              ) : (
                <div className="empty-state">No source coverage data available yet.</div>
              )}
            </div>
          </section>
        ) : null}

        {view === "stories" ? (
          <section className="view">
            <div className="filter-row">
              <select value={storyClusterStatusFilter} onChange={(event) => setStoryClusterStatusFilter(event.target.value)}>
                <option value="">All validation states</option>
                <option value="validated">Validated</option>
                <option value="multi_source">Multi-source</option>
                <option value="single_source">Single-source</option>
              </select>
              <select value={storyClusterDays} onChange={(event) => setStoryClusterDays(Number(event.target.value))}>
                <option value={7}>Last 7 days</option>
                <option value={14}>Last 14 days</option>
                <option value={30}>Last 30 days</option>
                <option value={90}>Last 90 days</option>
              </select>
              <button className="primary-button" type="button" onClick={rebuildStoryClusters}>
                Rebuild Story Clusters
              </button>
              {storyStatus ? <p className="muted">{storyStatus}</p> : null}
            </div>
            <div className="metric-grid compact-metrics">
              <Metric label="Validated" value={storyClusterData.filter((cluster) => cluster.status === "validated").length} caption="high-confidence clusters" icon={ShieldCheck} />
              <Metric label="Multi-source" value={storyClusterData.filter((cluster) => (cluster.original_source_count ?? cluster.source_count) >= 2).length} caption="original portals" icon={Globe2} />
              <Metric label="Single-source" value={storyClusterData.filter((cluster) => cluster.status === "single_source").length} caption="needs verification" icon={Bell} />
              <Metric label="Aggregator" value={storyClusterData.filter((cluster) => cluster.aggregator_source_count > 0).length} caption="indexed by TIME-like sources" icon={Activity} />
            </div>
            <div className="trend-grid">
              {storyClusterData.length ? (
                storyClusterData.map((cluster) => (
                  <article className="trend-card" key={cluster.id}>
                    <div>
                      <div className="card-meta">
                        <Pill tone={cluster.status === "validated" ? "green" : cluster.status === "multi_source" ? "gold" : "coral"}>
                          {cluster.status.replaceAll("_", " ")}
                        </Pill>
                        <Pill>{cluster.original_source_count ?? cluster.source_count} original</Pill>
                        {cluster.aggregator_source_count ? <Pill tone="gold">{cluster.aggregator_source_count} aggregator</Pill> : null}
                        <Pill>{cluster.article_count} articles</Pill>
                        <Pill>{Math.round(cluster.average_reliability * 100)}% trust</Pill>
                        <Pill>{cluster.high_reliability_source_count} high-rel</Pill>
                        {cluster.spread_hours !== null && cluster.spread_hours !== undefined ? <Pill>{cluster.spread_hours}h</Pill> : null}
                      </div>
                      <h3>{cluster.title}</h3>
                      <p>{cluster.validation_explanation}</p>
                      {cluster.summary ? <p className="muted">{cluster.summary}</p> : null}
                      <div className="tag-row">
                        {cluster.sources.slice(0, 8).map((source) => (
                          <Pill key={`${cluster.id}-${source}`}>{source}</Pill>
                        ))}
                      </div>
                      {cluster.risk_flags.length ? (
                        <div className="tag-row">
                          {cluster.risk_flags.map((flag) => <Pill tone="coral" key={`${cluster.id}-${flag}`}>{flag.replaceAll("_", " ")}</Pill>)}
                        </div>
                      ) : null}
                      <div className="article-list compact">
                        {cluster.articles.slice(0, 4).map((article) => (
                          <a className="text-button" href={article.url} target="_blank" rel="noreferrer" key={article.article_id}>
                            {article.source_name}: {article.title}
                          </a>
                        ))}
                      </div>
                      <div className="tag-row">
                        <button className="text-button" type="button" onClick={() => setSelectedStoryCluster(cluster)}>
                          Open Validation
                        </button>
                        <button className="text-button" type="button" onClick={() => createStoryClusterAlert(cluster)}>
                          Alert On Spread
                        </button>
                      </div>
                    </div>
                    <div className="trend-score">{cluster.original_source_count ?? cluster.source_count}</div>
                  </article>
                ))
              ) : (
                <div className="empty-state">No story clusters built yet.</div>
              )}
            </div>
          </section>
        ) : null}

        {view === "trends" ? (
          <section className="view">
            <TrendMovementChart trends={trendData} />
            <div className="trend-grid">
              {trendData.map((trend) => (
                <TrendCard trend={trend} key={trend.entity_id} />
              ))}
            </div>
          </section>
        ) : null}

        {view === "alerts" ? (
          <section className="view">
            <Panel
              eyebrow="Monitoring"
              title="Alert Rules"
              action={<Pill tone="green">{alertData.filter((alert) => alert.is_active).length} active</Pill>}
            >
              <div className="alert-list">
                {alertData.length ? alertData.map((alert) => (
                  <AlertCard alert={alert} key={alert.id} onDeactivate={deactivateAlert} />
                )) : (
                  <div className="empty-state">No alerts configured yet.</div>
                )}
                {alertOpsStatus ? <div className="empty-state">{alertOpsStatus}</div> : null}
              </div>
            </Panel>
          </section>
        ) : null}

        {selectedArticle ? (
          <div className="drawer-backdrop" onClick={() => setSelectedArticle(undefined)}>
            <aside className="article-drawer" onClick={(event) => event.stopPropagation()}>
              <div className="panel-header">
                <div>
                  <p className="eyebrow">{selectedArticle.source_name}</p>
                  <h3>{selectedArticle.title}</h3>
                </div>
                <button className="icon-button" onClick={() => setSelectedArticle(undefined)} aria-label="Close article">
                  X
                </button>
              </div>
              <div className="card-meta">
                <Pill tone="gold">Published {dateLabel(selectedArticle.published_at)}</Pill>
                <Pill>Fetched {dateLabel(selectedArticle.fetched_at)}</Pill>
                <Pill>Ingested {dateLabel(selectedArticle.ingested_at)}</Pill>
                <Pill tone="green">{selectedArticle.ingestion_method}</Pill>
                {selectedArticle.platform ? <Pill tone="green">{selectedArticle.platform}</Pill> : null}
                {selectedArticle.platform_account_name ? (
                  <Pill>{selectedArticle.platform_account_name}</Pill>
                ) : null}
                <Pill tone="green">{selectedArticle.language}</Pill>
                {selectedArticle.word_count ? <Pill>{selectedArticle.word_count} words</Pill> : null}
                <Pill tone={selectedArticle.quality_status === "excluded" ? "coral" : selectedArticle.quality_status === "approved" ? "green" : "gold"}>
                  {selectedArticle.quality_status.replaceAll("_", " ")}
                </Pill>
              </div>
              {selectedArticle.quality_notes ? <p className="muted">{selectedArticle.quality_notes}</p> : null}
              <div className="drawer-section">
                <p className="eyebrow">Summary</p>
                <p>{selectedArticle.summaries?.[0]?.text || "No summary available yet."}</p>
              </div>
              <div className="drawer-section">
                <p className="eyebrow">Entities</p>
                <div className="tag-row">
                  {selectedArticle.entities.length ? (
                    selectedArticle.entities.map((entity) => (
                      <Pill key={entity.entity_id}>{entity.name}</Pill>
                    ))
                  ) : (
                    <span className="muted">No entities extracted.</span>
                  )}
                </div>
              </div>
              <div className="drawer-section article-body">
                <p className="eyebrow">Article Text</p>
                <p>{selectedArticle.content || "Full text is not stored for this article."}</p>
              </div>
              <a className="open-link" href={selectedArticle.url} target="_blank" rel="noreferrer">
                Open original article
              </a>
            </aside>
          </div>
        ) : null}

        {selectedSourceDrilldown ? (
          <div className="drawer-backdrop" onClick={() => setSelectedSourceDrilldown(undefined)}>
            <aside className="article-drawer" onClick={(event) => event.stopPropagation()}>
              <div className="panel-header">
                <div>
                  <p className="eyebrow">Ingestion Failure Drilldown</p>
                  <h3>{selectedSourceDrilldown.source?.name || "Unmatched source"}</h3>
                </div>
                <button className="icon-button" onClick={() => setSelectedSourceDrilldown(undefined)} aria-label="Close source drilldown">
                  X
                </button>
              </div>
              <div className="card-meta">
                {selectedSourceDrilldown.source ? (
                  <>
                    <Pill tone={selectedSourceDrilldown.source.is_active ? "green" : "coral"}>
                      {selectedSourceDrilldown.source.is_active ? "active" : "disabled"}
                    </Pill>
                    <Pill>{selectedSourceDrilldown.source.source_type}</Pill>
                    <Pill>{selectedSourceDrilldown.source.political_leaning}</Pill>
                    <Pill tone="gold">{Math.round(selectedSourceDrilldown.source.reliability_score * 100)}% reliability</Pill>
                  </>
                ) : (
                  <Pill tone="gold">not in source table</Pill>
                )}
                <Pill>{selectedSourceDrilldown.recent_runs.length} recent runs</Pill>
              </div>
              <div className="drawer-section">
                <p className="eyebrow">Suggested Fix</p>
                <p>{selectedSourceDrilldown.suggested_fix}</p>
                {selectedSourceDrilldown.latest_error ? <p className="limit-warning">{selectedSourceDrilldown.latest_error}</p> : null}
              </div>
              {selectedSourceDrilldown.source ? (
                <div className="drawer-section">
                  <p className="eyebrow">Source Config</p>
                  <div className="source-config-controls">
                    <label className="checkbox-row">
                      <input
                        type="checkbox"
                        checked={selectedSourceDrilldown.source.is_active}
                        onChange={(event) => editSource(selectedSourceDrilldown.source!.source_id, { is_active: event.target.checked })}
                      />
                      Active
                    </label>
                    <label>
                      Reliability
                      <input
                        type="number"
                        min="0"
                        max="1"
                        step="0.05"
                        defaultValue={selectedSourceDrilldown.source.reliability_score}
                        onBlur={(event) => editSource(selectedSourceDrilldown.source!.source_id, { reliability_score: Number(event.target.value) })}
                      />
                    </label>
                    <label>
                      Type
                      <select
                        defaultValue={selectedSourceDrilldown.source.source_type}
                        onChange={(event) => editSource(selectedSourceDrilldown.source!.source_id, { source_type: event.target.value })}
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
                        defaultValue={selectedSourceDrilldown.source.political_leaning}
                        onChange={(event) => editSource(selectedSourceDrilldown.source!.source_id, { political_leaning: event.target.value })}
                      >
                        <option value="unknown">Unknown</option>
                        <option value="left">Left</option>
                        <option value="center">Center</option>
                        <option value="right">Right</option>
                        <option value="government">Government</option>
                        <option value="opposition">Opposition</option>
                      </select>
                    </label>
                    <label className="wide-control">
                      Ownership / notes
                      <input
                        defaultValue={selectedSourceDrilldown.source.ownership || ""}
                        onBlur={(event) => editSource(selectedSourceDrilldown.source!.source_id, { ownership: event.target.value })}
                      />
                    </label>
                  </div>
                  <p className="muted">{selectedSourceDrilldown.source.url}</p>
                </div>
              ) : null}
              <div className="drawer-section">
                <p className="eyebrow">Recent Runs</p>
                <div className="source-list">
                  {selectedSourceDrilldown.recent_runs.map((run) => (
                    <article className="source-card" key={run.id}>
                      <div className="source-main">
                        <div>
                          <div className="card-meta">
                            <Pill tone={run.status === "healthy" || run.status === "caught_up" || run.status === "rss_only" ? "green" : run.status === "degraded" ? "gold" : "coral"}>
                              {run.status.replaceAll("_", " ")}
                            </Pill>
                            <Pill>run #{run.run_id}</Pill>
                            <Pill>{dateLabel(run.checked_at)}</Pill>
                            {run.stopped_early ? <Pill tone="gold">stopped on duplicates</Pill> : null}
                          </div>
                          <p>
                            discovered {run.discovered_urls}, scraped {run.scraped_count}, RSS {run.rss_count}, raw {run.raw_count}, new {run.new_count}, dupes {run.duplicate_count + run.duplicate_fuzzy_count}
                          </p>
                          {run.error_sample ? <p className="limit-warning">{run.error_sample}</p> : null}
                        </div>
                        <strong>{run.error_count + run.failed_count}</strong>
                      </div>
                    </article>
                  ))}
                </div>
              </div>
            </aside>
          </div>
        ) : null}

        {selectedScraperPreflight ? (
          <div className="drawer-backdrop" onClick={() => setSelectedScraperPreflight(undefined)}>
            <aside className="article-drawer" onClick={(event) => event.stopPropagation()}>
              <div className="panel-header">
                <div>
                  <p className="eyebrow">Scraper Preflight</p>
                  <h3>{selectedScraperPreflight.source_name}</h3>
                </div>
                <button className="icon-button" onClick={() => setSelectedScraperPreflight(undefined)} aria-label="Close scraper preflight">
                  X
                </button>
              </div>
              <div className="card-meta">
                <Pill tone={selectedScraperPreflight.status === "healthy" ? "green" : selectedScraperPreflight.status === "degraded" ? "gold" : "coral"}>
                  {selectedScraperPreflight.status.replaceAll("_", " ")}
                </Pill>
                {selectedScraperPreflight.scraper_enabled ? <Pill tone="green">scraper enabled</Pill> : <Pill tone="gold">scraper disabled</Pill>}
                {selectedScraperPreflight.rss_enabled ? <Pill>RSS enabled</Pill> : <Pill tone="gold">RSS disabled</Pill>}
              </div>
              <div className="metric-grid compact-metrics">
                <Metric label="Links" value={selectedScraperPreflight.discovered_urls} caption="discovered" icon={Globe2} />
                <Metric label="Extracted" value={selectedScraperPreflight.success_count} caption="article pages" icon={Newspaper} />
                <Metric label="Failed" value={selectedScraperPreflight.failed_count} caption="preflight sample" icon={Bell} />
                <Metric label="Avg Words" value={selectedScraperPreflight.average_word_count} caption="quality" icon={FileText} accent />
                <Metric label="Min Words" value={selectedScraperPreflight.min_word_count || 0} caption="shortest success" icon={FileText} />
              </div>
              <div className="drawer-section">
                <p className="eyebrow">Suggested Fix</p>
                <p>{selectedScraperPreflight.suggested_fix}</p>
                {selectedScraperPreflight.error_sample ? <p className="limit-warning">{selectedScraperPreflight.error_sample}</p> : null}
              </div>
              <div className="drawer-section">
                <p className="eyebrow">Failed URLs</p>
                <div className="source-list">
                  {selectedScraperPreflight.failure_details?.length ? selectedScraperPreflight.failure_details.map((failure) => (
                    <article className="draft-card" key={`${failure.url}-${failure.error}`}>
                      <div className="card-meta">
                        <Pill tone="coral">{failure.error || "failed"}</Pill>
                        <Pill>{failure.word_count || 0} words</Pill>
                      </div>
                      {failure.title ? <strong>{failure.title}</strong> : null}
                      <a className="article-title" href={failure.url} target="_blank" rel="noreferrer">{failure.url}</a>
                    </article>
                  )) : <div className="empty-state">No failed URLs in this sample.</div>}
                </div>
              </div>
              <div className="drawer-section">
                <p className="eyebrow">Sample URLs</p>
                <div className="source-list">
                  {selectedScraperPreflight.sample_urls.length ? selectedScraperPreflight.sample_urls.map((url) => (
                    <article className="draft-card" key={url}>
                      <a className="article-title" href={url} target="_blank" rel="noreferrer">{url}</a>
                    </article>
                  )) : <div className="empty-state">No sample URLs discovered.</div>}
                </div>
              </div>
            </aside>
          </div>
        ) : null}

        {selectedStoryCluster ? (
          <StoryClusterDetail
            cluster={selectedStoryCluster}
            onClose={() => setSelectedStoryCluster(undefined)}
            onCreateAlert={createStoryClusterAlert}
          />
        ) : null}

        {selectedResponsePack ? (
          <div className="drawer-backdrop" onClick={() => setSelectedResponsePack(undefined)}>
            <aside className="article-drawer" onClick={(event) => event.stopPropagation()}>
              <div className="panel-header">
                <div>
                  <p className="eyebrow">Response Assistant</p>
                  <h3>{selectedResponsePack.watchlist_item.label}</h3>
                </div>
                <button className="icon-button" onClick={() => setSelectedResponsePack(undefined)} aria-label="Close response pack">
                  X
                </button>
              </div>
              <div className="card-meta">
                <Pill tone="coral">{selectedResponsePack.severity}</Pill>
                <Pill>{selectedResponsePack.client.name}</Pill>
                <Pill tone="green">{selectedResponsePack.client.plan}</Pill>
                <button className="text-button" onClick={saveResponsePackAsIncident}>
                  Save Case
                </button>
                <button className="text-button" onClick={generateResponsePackPdf}>
                  Export PDF
                </button>
                <button className="text-button" onClick={saveResponsePack}>
                  Save Pack
                </button>
                <button className="text-button" onClick={loadResponsePackTimeline}>
                  Load Timeline
                </button>
                <button
                  className="text-button"
                  onClick={() => copyTextToClipboard(responsePackCopyText(), setResponsePackReportStatus, "Press statement copied.")}
                >
                  Copy Press Statement
                </button>
              </div>
              {incidentSaveStatus ? <p className="muted">{incidentSaveStatus}</p> : null}
              {responsePackReportStatus ? <p className="muted">{responsePackReportStatus}</p> : null}
              {savedBriefingStatus ? <p className="muted">{savedBriefingStatus}</p> : null}

              <div className="drawer-section">
                <p className="eyebrow">Situation</p>
                <div className="card-meta">
                  <Pill tone={selectedResponsePack.confidence.level === "high" ? "green" : selectedResponsePack.confidence.level === "medium" ? "gold" : "coral"}>
                    Confidence {selectedResponsePack.confidence.score ?? "-"} / 100
                  </Pill>
                  <Pill>{selectedResponsePack.confidence.article_count ?? 0} articles</Pill>
                  <Pill>{selectedResponsePack.confidence.source_count ?? 0} sources</Pill>
                </div>
                <p>{selectedResponsePack.situation_summary}</p>
                {selectedResponsePack.confidence.reason ? <p className="muted">{selectedResponsePack.confidence.reason}</p> : null}
              </div>

              <div className="drawer-section attack-diagnosis">
                <p className="eyebrow">Attack Diagnosis</p>
                <div className="response-summary-grid">
                  <article>
                    <span>What</span>
                    <strong>{selectedResponsePack.attack_analysis.what_is_the_attack || "Pattern under review"}</strong>
                    <p>{selectedResponsePack.attack_analysis.why_it_matters || "Read the source trail before choosing a public line."}</p>
                  </article>
                  <article>
                    <span>Where</span>
                    <strong>{selectedResponsePack.attack_analysis.source_depth || "Source depth unknown"}</strong>
                    <p>{selectedResponsePack.attack_analysis.where_it_spread || "Open the timeline for spread context."}</p>
                  </article>
                  <article>
                    <span>Safest angle</span>
                    <strong>{selectedResponsePack.severity}</strong>
                    <p>{selectedResponsePack.attack_analysis.safest_response_angle || selectedResponsePack.recommended_posture}</p>
                  </article>
                  <article>
                    <span>History</span>
                    <strong>{precedentLabel(selectedResponsePack.precedent.status)}</strong>
                    <p>{selectedResponsePack.attack_analysis.historical_context_note || selectedResponsePack.precedent.headline}</p>
                  </article>
                </div>
                {selectedResponsePack.attack_analysis.ai_explanation ? (
                  <div className="strategy-block">
                    <strong>AI explanation</strong>
                    <p>{selectedResponsePack.attack_analysis.ai_explanation}</p>
                  </div>
                ) : null}
                {selectedResponsePack.attack_analysis.top_sources?.length ? (
                  <div className="tag-row">
                    {selectedResponsePack.attack_analysis.top_sources.map((source) => <Pill key={source}>{source}</Pill>)}
                  </div>
                ) : null}
              </div>

              <PrecedentPanel precedent={selectedResponsePack.precedent} />
              <ResponsePacketSummary
                pack={selectedResponsePack}
                timeline={selectedTimeline?.watchlist_item.id === selectedResponsePack.watchlist_item.id ? selectedTimeline : undefined}
              />
              <AttackTimelineContext
                timeline={selectedTimeline?.watchlist_item.id === selectedResponsePack.watchlist_item.id ? selectedTimeline : undefined}
              />
              <ResponseDecisionGate pack={selectedResponsePack} />
              <ResponseStrategyPanel pack={selectedResponsePack} />
              <GroundingContractPanel contract={selectedResponsePack.grounding_contract} />

              <div className="drawer-section">
                <p className="eyebrow">Recommended Posture</p>
                <p>{selectedResponsePack.recommended_posture}</p>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Source-Backed Evidence</p>
                <div className="draft-list">
                  {selectedResponsePack.evidence_brief.length ? selectedResponsePack.evidence_brief.map((item) => (
                    <article className="draft-card" key={item.article_id}>
                      <div className="card-meta">
                        <Pill>{item.source_name}</Pill>
                        <Pill tone="gold">{dateLabel(item.published_at)}</Pill>
                      </div>
                      <a href={item.url} target="_blank" rel="noreferrer">{item.claim}</a>
                      <p className="muted">{item.use_in_briefing}</p>
                    </article>
                  )) : <div className="empty-state">No source-backed evidence found for this watchlist item.</div>}
                </div>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Citation Pack</p>
                <div className="draft-list">
                  {selectedResponsePack.citation_pack.length ? selectedResponsePack.citation_pack.map((item) => (
                    <article className="draft-card" key={item.label}>
                      <div className="card-meta">
                        <Pill tone="green">[{item.label}]</Pill>
                        {item.source_name ? <Pill>{item.source_name}</Pill> : null}
                        {item.published_at ? <Pill tone="gold">{dateLabel(item.published_at)}</Pill> : null}
                        {/* Counting citations overcounts when they are
                            one story reaching several desks. */}
                        {item.corroboration === "same_moment"
                          ? <Pill tone="coral">same moment as another outlet</Pill>
                          : item.corroboration === "first_report"
                            ? <Pill tone="gold">first of a simultaneous group</Pill>
                            : null}
                      </div>
                      {item.url ? <a href={item.url} target="_blank" rel="noreferrer">{item.claim || item.inline}</a> : <strong>{item.claim || item.inline}</strong>}
                      <p className="muted">{item.safe_use}</p>
                    </article>
                  )) : <div className="empty-state">No citations because no source evidence was available.</div>}
                </div>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Claim Support Matrix</p>
                <div className="draft-list">
                  {selectedResponsePack.claim_support_matrix.length ? selectedResponsePack.claim_support_matrix.map((item) => (
                    <article className="draft-card" key={item.claim}>
                      <div className="card-meta">
                        {/* A burst is not corroboration, so it does not get the
                            green pill that says it is safe to use. */}
                        <Pill tone={claimStatusTone(item.status)}>
                          {item.status.replaceAll("_", " ")}
                        </Pill>
                        <Pill>{item.supporting_source_count} sources</Pill>
                        <Pill>{item.supporting_article_count} articles</Pill>
                        {item.legal_review_required ? <Pill tone="coral">legal review</Pill> : null}
                      </div>
                      <strong>{item.claim}</strong>
                      <p>{item.safe_use}</p>
                    </article>
                  )) : <div className="empty-state">No claim support rows for this response pack.</div>}
                </div>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Claims To Verify Before Responding</p>
                <ul className="response-list">
                  {selectedResponsePack.claims_to_verify.map((claim) => (
                    <li key={claim}>{claim}</li>
                  ))}
                </ul>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Legal Review Flags</p>
                <ul className="response-list">
                  {selectedResponsePack.legal_review_flags.map((flag) => (
                    <li key={flag}>{flag}</li>
                  ))}
                </ul>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Legal Context To Verify</p>
                <div className="draft-list">
                  {selectedResponsePack.legal_context.length ? selectedResponsePack.legal_context.map((item) => (
                    <article className="draft-card" key={`${item.area}-${item.use_for}`}>
                      <div className="card-meta">
                        <Pill tone={item.status === "lawyer_verified" || item.status === "official" ? "green" : "gold"}>
                          {item.status.replaceAll("_", " ")}
                        </Pill>
                        {item.requires_lawyer_review ? <Pill tone="coral">lawyer review</Pill> : null}
                        {item.legal_basis_status ? <Pill>{item.legal_basis_status.replaceAll("_", " ")}</Pill> : null}
                      </div>
                      <strong>{item.area}</strong>
                      <p>{item.guidance}</p>
                      {item.safe_use ? <p className="muted">{item.safe_use}</p> : null}
                      {item.source_url ? <a href={item.source_url} target="_blank" rel="noreferrer">{item.use_for}</a> : <p className="muted">{item.use_for}</p>}
                    </article>
                  )) : <div className="empty-state">No legal context matched this response pack.</div>}
                </div>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Evidence Steps</p>
                <ul className="response-list">
                  {selectedResponsePack.evidence_steps.map((step) => (
                    <li key={step}>{step}</li>
                  ))}
                </ul>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Draft Responses</p>
                <ResponseDraftVersionList
                  drafts={selectedResponsePack.draft_responses}
                  language={responseDraftLanguage}
                  onLanguageChange={setResponseDraftLanguage}
                  onStatusChange={updateResponseDraftStatus}
                  onCopy={(text) => copyTextToClipboard(text, setResponsePackReportStatus, "Draft copied.")}
                />
              </div>

              <SafetyNotice />

              <div className="drawer-section">
                <p className="eyebrow">Source Trail</p>
                <div className="article-list compact">
                  {selectedResponsePack.source_articles.map((article) => (
                    <ArticleCard article={article} key={article.id} onInspect={setSelectedArticle} />
                  ))}
                </div>
              </div>

              <p className="muted">{selectedResponsePack.disclaimer}</p>
            </aside>
          </div>
        ) : null}

        {selectedIncident ? (
          <div className="drawer-backdrop" onClick={() => setSelectedIncident(undefined)}>
            <aside className="article-drawer" onClick={(event) => event.stopPropagation()}>
              <div className="panel-header">
                <div>
                  <p className="eyebrow">Case File</p>
                  <h3>{selectedIncident.title}</h3>
                </div>
                <button className="icon-button" onClick={() => setSelectedIncident(undefined)} aria-label="Close case">
                  X
                </button>
              </div>
              <div className="card-meta">
                <Pill tone={selectedIncident.severity === "critical" || selectedIncident.severity === "high" ? "coral" : "gold"}>
                  {selectedIncident.severity}
                </Pill>
                <Pill>{selectedIncident.status}</Pill>
                <Pill tone="gold">Created {dateLabel(selectedIncident.created_at)}</Pill>
                <button className="text-button icon-text" onClick={generateIncidentPdf}>
                  <FileText size={14} />
                  Generate PDF
                </button>
              </div>
              {incidentReportStatus ? <p className="muted">{incidentReportStatus}</p> : null}

              <div className="drawer-section">
                <p className="eyebrow">Workflow Status</p>
                <div className="status-row">
                  {["open", "monitoring", "responded", "legal_review", "closed"].map((status) => (
                    <button
                      className={`status-button ${selectedIncident.status === status ? "is-active" : ""}`}
                      key={status}
                      onClick={() => updateIncidentStatus(status)}
                    >
                      {status.replace("_", " ")}
                    </button>
                  ))}
                </div>
                {incidentUpdateStatus ? <p className="muted">{incidentUpdateStatus}</p> : null}
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Summary</p>
                <p>{selectedIncident.summary || "No summary saved."}</p>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Recommended Posture</p>
                <p>{selectedIncident.recommended_posture || "No recommendation saved."}</p>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Legal Review Flags</p>
                <ul className="response-list">
                  {selectedIncident.legal_review_flags.length ? (
                    selectedIncident.legal_review_flags.map((flag) => <li key={flag}>{flag}</li>)
                  ) : (
                    <li>No flags saved.</li>
                  )}
                </ul>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Evidence Steps</p>
                <ul className="response-list">
                  {selectedIncident.evidence_steps.length ? (
                    selectedIncident.evidence_steps.map((step) => <li key={step}>{step}</li>)
                  ) : (
                    <li>No evidence steps saved.</li>
                  )}
                </ul>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Evidence Trail</p>
                <div className="evidence-list">
                  {evidenceData.length ? (
                    evidenceData.map((item) => (
                      <article className="draft-card" key={item.id}>
                        <div className="card-meta">
                          <Pill tone="gold">{item.evidence_type}</Pill>
                          <Pill>{item.source_name || "source"}</Pill>
                          <Pill>{dateLabel(item.captured_at)}</Pill>
                        </div>
                        <a className="article-title" href={item.url} target="_blank" rel="noreferrer">
                          {item.title || item.url}
                        </a>
                        {item.notes ? <p>{item.notes}</p> : null}
                      </article>
                    ))
                  ) : (
                    <div className="empty-state">No evidence attached yet.</div>
                  )}
                </div>
                <form className="admin-form evidence-form" onSubmit={saveEvidence}>
                  <label>
                    Evidence URL
                    <input
                      value={evidenceForm.url}
                      onChange={(event) => setEvidenceForm({ ...evidenceForm, url: event.target.value })}
                      placeholder="https://..."
                      required
                    />
                  </label>
                  <div className="form-grid">
                    <label>
                      Title
                      <input
                        value={evidenceForm.title}
                        onChange={(event) => setEvidenceForm({ ...evidenceForm, title: event.target.value })}
                        placeholder="optional"
                      />
                    </label>
                    <label>
                      Source
                      <input
                        value={evidenceForm.source_name}
                        onChange={(event) => setEvidenceForm({ ...evidenceForm, source_name: event.target.value })}
                        placeholder="optional"
                      />
                    </label>
                  </div>
                  <label>
                    Notes
                    <input
                      value={evidenceForm.notes}
                      onChange={(event) => setEvidenceForm({ ...evidenceForm, notes: event.target.value })}
                      placeholder="what this proves"
                    />
                  </label>
                  <button className="primary-button" type="submit">Attach Evidence</button>
                  {evidenceStatus ? <p className="muted">{evidenceStatus}</p> : null}
                </form>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Saved Drafts</p>
                <ResponseDraftVersionList
                  drafts={selectedIncident.draft_responses}
                  language={responseDraftLanguage}
                  onLanguageChange={setResponseDraftLanguage}
                  onStatusChange={updateIncidentDraftStatus}
                  onCopy={(text) => copyTextToClipboard(text, setIncidentUpdateStatus, "Draft copied.")}
                />
              </div>
            </aside>
          </div>
        ) : null}

        {selectedTimeline ? (
          <div className="drawer-backdrop" onClick={() => setSelectedTimeline(undefined)}>
            <aside className="article-drawer" onClick={(event) => event.stopPropagation()}>
              <div className="panel-header">
                <div>
                  <p className="eyebrow">Attack Timeline</p>
                  <h3>{selectedTimeline.watchlist_item.label}</h3>
                </div>
                <button className="icon-button" onClick={() => setSelectedTimeline(undefined)} aria-label="Close timeline">
                  X
                </button>
              </div>
              <div className="card-meta">
                <Pill tone="gold">{selectedTimeline.event_count} events</Pill>
                <Pill>{selectedTimeline.period_days} days</Pill>
                <Pill>{selectedTimeline.source_count ?? selectedTimeline.amplifiers.length} sources</Pill>
                {selectedTimeline.spread_label ? <Pill tone="green">{selectedTimeline.spread_label.replaceAll("_", " ")}</Pill> : null}
              </div>
              {selectedTimeline.timeline_summary ? (
                <div className="drawer-section">
                  <p className="eyebrow">Timeline Summary</p>
                  <p>{selectedTimeline.timeline_summary}</p>
                  {selectedTimeline.recommended_urgency ? <p className="muted">{selectedTimeline.recommended_urgency}</p> : null}
                </div>
              ) : null}

              <div className="drawer-section">
                <p className="eyebrow">First Seen</p>
                {selectedTimeline.first_seen ? (
                  <a className="article-title" href={selectedTimeline.first_seen.url} target="_blank" rel="noreferrer">
                    {selectedTimeline.first_seen.source_name}: {selectedTimeline.first_seen.title}
                  </a>
                ) : (
                  <p>No events found.</p>
                )}
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Attack Categories</p>
                <div className="tag-row">
                  {Object.keys(selectedTimeline.attack_categories).length ? (
                    Object.entries(selectedTimeline.attack_categories).map(([category, count]) => (
                      <Pill key={category} tone="gold">{category.replaceAll("_", " ")} · {count}</Pill>
                    ))
                  ) : (
                    <span className="muted">No attack categories detected.</span>
                  )}
                </div>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Amplifiers</p>
                <div className="tag-row">
                  {selectedTimeline.amplifiers.map((source) => (
                    <Pill key={source.source_name}>{source.source_name} · {source.count}</Pill>
                  ))}
                </div>
              </div>

              <div className="drawer-section">
                <p className="eyebrow">Spread Events</p>
                <div className="timeline-list">
                  {selectedTimeline.events.map((event) => (
                    <article className="timeline-event" key={`${event.article_id}-${event.event_at}`}>
                      <div className="timeline-dot" />
                      <div>
                        <div className="card-meta">
                          <Pill>{dateLabel(event.event_at)}</Pill>
                          <Pill>{event.source_name}</Pill>
                          <Pill tone={event.attack_language ? "coral" : "default"}>
                            {event.attack_language ? "attack signal" : "mention"}
                          </Pill>
                        </div>
                        <a className="article-title" href={event.url} target="_blank" rel="noreferrer">
                          {event.title}
                        </a>
                        {event.attack_categories.length ? (
                          <div className="tag-row">
                            {event.attack_categories.map((category) => (
                              <Pill key={category} tone="gold">{category.replaceAll("_", " ")}</Pill>
                            ))}
                          </div>
                        ) : null}
                      </div>
                    </article>
                  ))}
                </div>
              </div>
            </aside>
          </div>
        ) : null}
      </main>
    </div>
  );
}

