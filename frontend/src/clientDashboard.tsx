/** The one client screen: a line of facts, a conversation, and the sources behind it.
 *
 *  This replaces five persona workspaces (clientWorkspaces.tsx, 1,800
 *  lines) with one layout. The reasons are in docs/PRODUCT_DIRECTION.md
 *  §1, and the short version is that the old screens were mostly
 *  furniture: an uppercase eyebrow over every block saying what the
 *  block was, a four-tile metric strip where two tiles read zero on
 *  every demo, a row of pills listing features rather than reporting
 *  anything, and a permanent paragraph of onboarding copy. None of it
 *  was about today's news.
 *
 *  Three zones, in order of how often a client needs them:
 *
 *  1. A status line. One row, plain sentences, no tiles. It is the
 *     answer to "is there anything today" and nothing else.
 *  2. The conversation, full width. This is the product.
 *  3. The sources behind the current answer, in a rail. The promise
 *     this product makes is that an answer is sourced; the rail is
 *     where that stops being a claim and becomes something to click.
 */

import { useEffect, useMemo, useRef } from "react";

import { useLanguage } from "./language";

import type {
  Article,
  Client,
  ClientChatResponse,
  ClientDailyBrief,
  ClientDashboard as ClientDashboardData,
  RiskItem,
  ClientChatTurn,
  ClientChatConversation,
} from "./api";

export const COVERAGE_WINDOWS = [7, 30, 90] as const;
export type CoverageWindow = (typeof COVERAGE_WINDOWS)[number];

type Props = {
  client?: Client;
  dash?: ClientDashboardData;
  dailyBrief?: ClientDailyBrief;
  /** The three windows the dashboard offers, as a type rather than a
      number, so a caller cannot pass 45 and get an empty selector. */
  windowDays: CoverageWindow;
  onWindowChange: (days: CoverageWindow) => void;
  chatQuestion: string;
  chatAnswer?: ClientChatResponse;
  /** The thread as the server last stored it, for a client arriving
   *  back at a page they reloaded. */
  restoredThread?: ClientChatTurn[];
  /** Earlier threads, newest first. */
  conversations?: ClientChatConversation[];
  /** The thread on screen, so it is not also offered as "earlier". */
  openConversationId?: number;
  onOpenConversation: (conversationId: number) => void;
  chatStatus: string;
  pending: boolean;
  onChatQuestionChange: (value: string) => void;
  onAskChat: (question?: string) => void;
  onNewChat: () => void;
  onInspectArticle: (article: Article) => void;
  onOpenRisks: () => void;
  onOpenMentions: () => void;
};

/* Date and time formats come from the language context: the status
   line opens with the weekday, so an English "Friday" is the first
   thing an Albanian speaker reads. */

/** A count the API may have stopped counting.
 *
 *  `matched_articles` is capped server-side and the old dashboard
 *  printed the cap as though it were the total -- a client with 2,000
 *  mentions and a client with exactly 500 both read "500". A ceiling
 *  reported as a measurement is the defect this product keeps making,
 *  so the plus sign is not decoration.
 */
function countLabel(value: number, capped: boolean, count: (value: number) => string): string {
  return capped ? `${count(value)}+` : count(value);
}

function numberOf(metrics: Record<string, number | string> | undefined, key: string): number {
  const raw = metrics?.[key];
  return typeof raw === "number" ? raw : Number(raw ?? 0) || 0;
}

/** What the watchlist is actually watching, as a phrase.
 *
 *  "14 new mentions" is not a fact a client can act on; "14 new
 *  mentions of Граѓански Фронт" is. Two labels is the point where the
 *  line stops being a sentence, so the rest become "and 3 more".
 */
function watchedPhrase(
  dash: ClientDashboardData | undefined,
  t: (key: string, vars?: Record<string, string | number>) => string,
): string {
  const labels = (dash?.watchlist ?? [])
    .filter((item) => item.alert_enabled !== false)
    .map((item) => item.label)
    .filter(Boolean);
  if (!labels.length) return "";
  if (labels.length === 1) return t("status.ofWatched", { watched: labels[0] });
  if (labels.length === 2) {
    return t("status.ofWatched", { watched: `${labels[0]}, ${labels[1]}` });
  }
  return t("status.ofWatched", {
    watched: `${labels[0]}, ${labels[1]}${t("status.and", { count: labels.length - 2 })}`,
  });
}

function unattributed(items: RiskItem[]): number {
  return items.reduce((total, item) => total + (item.unattributed_attack_count ?? 0), 0);
}

function attributed(items: RiskItem[]): number {
  return items.reduce((total, item) => total + (item.attack_count ?? 0), 0);
}

/** The top line: three to five facts about today, each one a link.
 *
 *  Deliberately not a tile strip. A tile has a border, a label, and a
 *  number that is usually zero; a sentence can leave itself out when
 *  there is nothing to say, which is what most days look like.
 */
function StatusLine({
  dash, dailyBrief, windowDays, onWindowChange, onOpenRisks, onOpenMentions,
}: {
  dash?: ClientDashboardData;
  dailyBrief?: ClientDailyBrief;
  windowDays: CoverageWindow;
  onWindowChange: (days: CoverageWindow) => void;
  onOpenRisks: () => void;
  onOpenMentions: () => void;
}) {
  const { t, day, count } = useLanguage();
  const metrics = dash?.metrics;
  const matched = numberOf(metrics, "matched_articles");
  const capped = Boolean(metrics?.matched_articles_capped);
  const risks = dash?.risk_items ?? [];
  const named = attributed(risks);
  const unnamed = unattributed(risks);
  const awaiting = risks.reduce((total, item) => total + (item.names_awaiting_review ?? 0), 0);

  const facts: Array<{ key: string; node: React.ReactNode }> = [];
  facts.push({ key: "day", node: <span>{day(new Date())}</span> });

  /* Only the short phrase that names the destination is the link. A
     browser renders a <button> as an atomic inline box whatever its
     display says, so a whole sentence inside one cannot break across
     lines -- each fact took a line of its own and the row became the
     tile strip again, in prose. A link should name where it goes
     anyway, not carry the sentence. */
  if (dash) {
    facts.push({
      key: "mentions",
      node: matched ? (
        <>
          <button type="button" className="status-link" onClick={onOpenMentions}>
            {t("status.mentions", { count: countLabel(matched, capped, count) })}
          </button>
          {watchedPhrase(dash, t)}
          {t("status.inDays", { days: windowDays })}
        </>
      ) : (
        <span>
          {t("status.nothingNew", { watched: watchedPhrase(dash, t), days: windowDays })}
        </span>
      ),
    });
  }

  if (named) {
    facts.push({
      key: "attacks",
      node: (
        <>
          <button type="button" className="status-link" onClick={onOpenRisks}>
            {t("status.withAttack", { count: named })}
          </button>
          {t("status.speakerNamed")}
        </>
      ),
    });
  }

  if (unnamed) {
    facts.push({
      key: "unattributed",
      node: (
        <>
          <button type="button" className="status-link" onClick={onOpenRisks}>
            {t("status.withAttack", { count: unnamed })}
          </button>
          {t("status.speakerUnknown")}
          {awaiting ? t("status.awaitingReview", { count: awaiting }) : ""}
        </>
      ),
    });
  }

  if (dailyBrief?.headline) {
    facts.push({
      key: "brief",
      node: <span>{t("status.briefReady", { headline: dailyBrief.headline })}</span>,
    });
  }

  return (
    <div className="status-line">
      <p className="status-facts">
        {facts.map((fact, index) => (
          <span className="status-fact" key={fact.key}>
            {index ? <span aria-hidden="true" className="status-dot"> · </span> : null}
            {fact.node}
          </span>
        ))}
      </p>
      <span className="status-window">
        {COVERAGE_WINDOWS.map((days) => (
          <button
            type="button"
            key={days}
            className={days === windowDays ? "is-active" : ""}
            aria-pressed={days === windowDays}
            onClick={() => onWindowChange(days)}
          >
            {days}d
          </button>
        ))}
      </span>
    </div>
  );
}

/** Answer text with its citation markers turned into something to click.
 *
 *  The markers were already in the text -- [S1], [L2] -- and the old
 *  screen rendered them as literal characters, so the one visible
 *  proof that an answer is sourced looked like a typo.
 */
function AnswerText({ text, onCite }: { text: string; onCite: (label: string) => void }) {
  const parts = text.split(/(\[[SL]\d+\])/g);
  return (
    <>
      {parts.map((part, index) => {
        const match = /^\[([SL]\d+)\]$/.exec(part);
        if (!match) return <span key={index}>{part}</span>;
        return (
          <button
            type="button"
            className="cite"
            key={index}
            onClick={() => onCite(match[1])}
            title={`Show source ${match[1]}`}
          >
            {match[1]}
          </button>
        );
      })}
    </>
  );
}

/** Questions worth asking, built from this client's own watchlist.
 *
 *  Generic starters ("What can you do?") are the chat equivalent of
 *  the onboarding paragraph that was deleted. These name the things
 *  the client is actually monitored for.
 */
function starterQuestions(
  dash: ClientDashboardData | undefined,
  t: (key: string, vars?: Record<string, string | number>) => string,
): string[] {
  const labels = (dash?.watchlist ?? []).map((item) => item.label).filter(Boolean);
  const worst = [...(dash?.risk_items ?? [])]
    .sort((a, b) => (b.risk_score ?? 0) - (a.risk_score ?? 0))[0];
  const questions = [t("starter.week")];
  if (worst?.label) questions.push(t("starter.behind", { label: worst.label.toLowerCase() }));
  if (labels[0]) questions.push(t("starter.outlets", { label: labels[0].toLowerCase() }));
  questions.push(t("starter.before"));
  return questions.slice(0, 4);
}

export function ClientDashboard({
  client,
  dash,
  dailyBrief,
  windowDays,
  onWindowChange,
  chatQuestion,
  chatAnswer,
  restoredThread,
  conversations,
  openConversationId,
  onOpenConversation,
  chatStatus,
  pending,
  onChatQuestionChange,
  onAskChat,
  onNewChat,
  onInspectArticle,
  onOpenRisks,
  onOpenMentions,
}: Props) {
  const { t, time } = useLanguage();
  /* This session's answer carries the whole conversation, so it
     wins. Before anything has been asked, the thread restored from
     the server stands in -- which is the difference between coming
     back to your own conversation and finding an empty page. */
  const history = chatAnswer?.history ?? restoredThread ?? [];
  const endRef = useRef<HTMLDivElement | null>(null);
  const railRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [history.length, pending]);

  /* The sources beside the answer, live or restored.
   *
   *  A restored thread's assistant turn still says "S1", because
   *  that is what was written at the time. Reading citations only
   *  from `chatAnswer` left those markers pointing at nothing after
   *  a reload: the answer cites a source the page cannot show and
   *  clicking it does nothing. The stored turn carries its own
   *  `citations`, so the last assistant turn supplies them when
   *  this session has no live answer. */
  const citations =
    chatAnswer?.citations
    ?? [...(restoredThread ?? [])]
      .reverse()
      .find((turn) => turn.role === "assistant" && turn.citations?.length)
      ?.citations
    ?? [];
  const byLabel = useMemo(() => {
    const index = new Map<string, (typeof citations)[number]>();
    for (const citation of citations) index.set(String(citation.label), citation);
    return index;
  }, [citations]);

  const articlesById = useMemo(() => {
    const index = new Map<number, Article>();
    for (const article of chatAnswer?.source_articles ?? []) index.set(article.id, article);
    return index;
  }, [chatAnswer]);

  function showCitation(label: string) {
    const target = railRef.current?.querySelector(`[data-cite="${label}"]`);
    if (target) {
      target.scrollIntoView({ block: "nearest", behavior: "smooth" });
      target.classList.add("is-flashed");
      window.setTimeout(() => target.classList.remove("is-flashed"), 1200);
    }
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!chatQuestion.trim() || pending) return;
    onAskChat(chatQuestion);
  }

  const starters = starterQuestions(dash, t);
  const empty = history.length === 0;
  /* Every thread except the one on screen. Listing the open one
     among "earlier questions" invites a click that appears to do
     nothing. */
  const earlier = (conversations ?? []).filter(
    (conversation) => conversation.id !== openConversationId,
  );

  return (
    <div className="desk">
      <StatusLine
        dash={dash}
        dailyBrief={dailyBrief}
        windowDays={windowDays}
        onWindowChange={onWindowChange}
        onOpenRisks={onOpenRisks}
        onOpenMentions={onOpenMentions}
      />

      <div className="desk-body">
        <section className="conversation" aria-label={t("desk.conversation")}>
          <div className="thread">
            {empty ? (
              <div className="thread-empty">
                <p>
                  {client?.name
                    ? t("desk.intro", { name: client.name })
                    : t("desk.introNoName")}
                </p>
              </div>
            ) : (
              history.map((turn) => (
                <article className={`turn turn-${turn.role}`} key={turn.id}>
                  {turn.role === "assistant" ? (
                    <div className="turn-body">
                      <AnswerText text={turn.content} onCite={showCitation} />
                    </div>
                  ) : (
                    <div className="turn-body">{turn.content}</div>
                  )}
                </article>
              ))
            )}

            {pending ? (
              <article className="turn turn-assistant">
                <div className="turn-body turn-pending">{chatStatus || t("desk.searching")}</div>
              </article>
            ) : null}

            {!pending && chatAnswer?.retrieval?.abstained ? (
              <p className="thread-note">
                {t("desk.noMatch")} {chatAnswer.retrieval.abstention_reason}
              </p>
            ) : null}

            <div ref={endRef} />
          </div>

          <form className="composer" onSubmit={submit}>
            {empty ? (
              <div className="starters">
                {starters.map((question) => (
                  <button
                    type="button"
                    className="starter"
                    key={question}
                    onClick={() => onAskChat(question)}
                  >
                    {question}
                  </button>
                ))}
              </div>
            ) : null}
            <div className="composer-row">
              <textarea
                className="composer-input"
                value={chatQuestion}
                rows={1}
                placeholder={t("desk.placeholder")}
                onChange={(event) => onChatQuestionChange(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    submit(event);
                  }
                }}
              />
              <button className="composer-send" type="submit" disabled={pending || !chatQuestion.trim()}>
                {t("desk.ask")}
              </button>
            </div>
            <div className="composer-footer">
              {history.length ? (
                <button type="button" className="link-button" onClick={onNewChat}>
                  {t("desk.newConversation")}
                </button>
              ) : null}
              {/* Earlier threads. A plain <details> rather than a
                  drawer or a second column: on a chat-first screen
                  the conversation is the page, and a sidebar of old
                  ones would be the furniture section 1 removed. */}
              {earlier.length ? (
                <details className="earlier">
                  <summary>{t("desk.earlier")}</summary>
                  <ul className="earlier-list">
                    {earlier.map((conversation) => (
                      <li key={conversation.id}>
                        <button
                          type="button"
                          className="link-button"
                          onClick={() => onOpenConversation(conversation.id)}
                        >
                          {conversation.title}
                        </button>
                        <span className="earlier-meta">
                          {time(new Date(conversation.updated_at))} &middot;{" "}
                          {t("desk.turns", { count: conversation.message_count })}
                        </span>
                      </li>
                    ))}
                  </ul>
                </details>
              ) : null}
              {chatStatus && !pending ? <span className="composer-status">{chatStatus}</span> : null}
            </div>
          </form>
        </section>

        <aside className="source-rail" ref={railRef} aria-label={t("rail.count", { count: citations.length })}>
          {citations.length ? (
            <>
              <p className="rail-head">{t("rail.count", { count: citations.length })}</p>
              {citations.map((citation) => {
                const article = articlesById.get(Number(citation.article_id));
                return (
                  <div className="rail-item" data-cite={String(citation.label)} key={String(citation.label)}>
                    <p className="rail-meta">
                      <span className="rail-label">{citation.label}</span>
                      {citation.source_name}
                      {citation.published_at ? ` · ${time(new Date(citation.published_at))}` : ""}
                    </p>
                    <p className="rail-claim">{citation.claim}</p>
                    <p className="rail-actions">
                      {article ? (
                        <button type="button" className="link-button" onClick={() => onInspectArticle(article)}>
                          {t("rail.open")}
                        </button>
                      ) : null}
                      {citation.url ? (
                        <a href={citation.url} target="_blank" rel="noreferrer">
                          {t("rail.portal")}
                        </a>
                      ) : null}
                    </p>
                  </div>
                );
              })}
            </>
          ) : (
            <p className="rail-head rail-quiet">{t("rail.empty")}</p>
          )}
        </aside>
      </div>
    </div>
  );
}
