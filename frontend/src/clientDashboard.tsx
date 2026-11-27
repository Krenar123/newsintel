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

import type {
  Article,
  Client,
  ClientChatResponse,
  ClientDailyBrief,
  ClientDashboard as ClientDashboardData,
  RiskItem,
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
  chatStatus: string;
  pending: boolean;
  onChatQuestionChange: (value: string) => void;
  onAskChat: (question?: string) => void;
  onNewChat: () => void;
  onInspectArticle: (article: Article) => void;
  onOpenRisks: () => void;
  onOpenMentions: () => void;
};

const DAY = new Intl.DateTimeFormat("en", {
  weekday: "long",
  day: "numeric",
  month: "long",
});

const TIME = new Intl.DateTimeFormat("en", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});

/** A count the API may have stopped counting.
 *
 *  `matched_articles` is capped server-side and the old dashboard
 *  printed the cap as though it were the total -- a client with 2,000
 *  mentions and a client with exactly 500 both read "500". A ceiling
 *  reported as a measurement is the defect this product keeps making,
 *  so the plus sign is not decoration.
 */
function countLabel(value: number, capped: boolean): string {
  return capped ? `${value.toLocaleString("en")}+` : value.toLocaleString("en");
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
function watchedPhrase(dash?: ClientDashboardData): string {
  const labels = (dash?.watchlist ?? [])
    .filter((item) => item.alert_enabled !== false)
    .map((item) => item.label)
    .filter(Boolean);
  if (!labels.length) return "";
  if (labels.length === 1) return ` of ${labels[0]}`;
  if (labels.length === 2) return ` of ${labels[0]} and ${labels[1]}`;
  return ` of ${labels[0]}, ${labels[1]} and ${labels.length - 2} more`;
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
  const metrics = dash?.metrics;
  const matched = numberOf(metrics, "matched_articles");
  const capped = Boolean(metrics?.matched_articles_capped);
  const risks = dash?.risk_items ?? [];
  const named = attributed(risks);
  const unnamed = unattributed(risks);
  const awaiting = risks.reduce((total, item) => total + (item.names_awaiting_review ?? 0), 0);

  const facts: Array<{ key: string; node: React.ReactNode }> = [];
  facts.push({ key: "day", node: <span>{DAY.format(new Date())}</span> });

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
            {countLabel(matched, capped)} {matched === 1 ? "mention" : "mentions"}
          </button>
          {watchedPhrase(dash)} in {windowDays} days
        </>
      ) : (
        <span>nothing new{watchedPhrase(dash)} in {windowDays} days</span>
      ),
    });
  }

  if (named) {
    facts.push({
      key: "attacks",
      node: (
        <>
          <button type="button" className="status-link" onClick={onOpenRisks}>
            {named} with attack language
          </button>
          , speaker named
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
            {unnamed} with attack language
          </button>
          , speaker not established
          {awaiting ? ` (${awaiting} awaiting review)` : ""}
        </>
      ),
    });
  }

  if (dailyBrief?.headline) {
    facts.push({ key: "brief", node: <span>brief ready: {dailyBrief.headline}</span> });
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
function starterQuestions(dash?: ClientDashboardData): string[] {
  const labels = (dash?.watchlist ?? []).map((item) => item.label).filter(Boolean);
  const worst = [...(dash?.risk_items ?? [])]
    .sort((a, b) => (b.risk_score ?? 0) - (a.risk_score ?? 0))[0];
  const questions = ["What has been said about me this week?"];
  if (worst?.label) questions.push(`What is behind ${worst.label.toLowerCase()}?`);
  if (labels[0]) questions.push(`Which outlets are driving ${labels[0].toLowerCase()}?`);
  questions.push("Has this come up before?");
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
  chatStatus,
  pending,
  onChatQuestionChange,
  onAskChat,
  onNewChat,
  onInspectArticle,
  onOpenRisks,
  onOpenMentions,
}: Props) {
  const history = chatAnswer?.history ?? [];
  const endRef = useRef<HTMLDivElement | null>(null);
  const railRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [history.length, pending]);

  const citations = chatAnswer?.citations ?? [];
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

  const starters = starterQuestions(dash);
  const empty = history.length === 0;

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
        <section className="conversation" aria-label="Conversation">
          <div className="thread">
            {empty ? (
              <div className="thread-empty">
                <p>
                  Ask about {client?.name ? <strong>{client.name}</strong> : "this account"} and
                  the answer comes from stored articles, with the sources beside it.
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
                <div className="turn-body turn-pending">{chatStatus || "Searching stored articles…"}</div>
              </article>
            ) : null}

            {!pending && chatAnswer?.retrieval?.abstained ? (
              <p className="thread-note">
                No stored article matched closely enough to answer from, so nothing was
                written. {chatAnswer.retrieval.abstention_reason}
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
                placeholder="Ask about coverage, a claim, or what to say"
                onChange={(event) => onChatQuestionChange(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    submit(event);
                  }
                }}
              />
              <button className="composer-send" type="submit" disabled={pending || !chatQuestion.trim()}>
                Ask
              </button>
            </div>
            <div className="composer-footer">
              {history.length ? (
                <button type="button" className="link-button" onClick={onNewChat}>
                  New conversation
                </button>
              ) : null}
              {chatStatus && !pending ? <span className="composer-status">{chatStatus}</span> : null}
            </div>
          </form>
        </section>

        <aside className="source-rail" ref={railRef} aria-label="Sources for this answer">
          {citations.length ? (
            <>
              <p className="rail-head">
                {citations.length} {citations.length === 1 ? "source" : "sources"} behind this answer
              </p>
              {citations.map((citation) => {
                const article = articlesById.get(Number(citation.article_id));
                return (
                  <div className="rail-item" data-cite={String(citation.label)} key={String(citation.label)}>
                    <p className="rail-meta">
                      <span className="rail-label">{citation.label}</span>
                      {citation.source_name}
                      {citation.published_at ? ` · ${TIME.format(new Date(citation.published_at))}` : ""}
                    </p>
                    <p className="rail-claim">{citation.claim}</p>
                    <p className="rail-actions">
                      {article ? (
                        <button type="button" className="link-button" onClick={() => onInspectArticle(article)}>
                          Open
                        </button>
                      ) : null}
                      {citation.url ? (
                        <a href={citation.url} target="_blank" rel="noreferrer">
                          Portal
                        </a>
                      ) : null}
                    </p>
                  </div>
                );
              })}
            </>
          ) : (
            <p className="rail-head rail-quiet">
              Sources appear here once you ask something.
            </p>
          )}
        </aside>
      </div>
    </div>
  );
}
