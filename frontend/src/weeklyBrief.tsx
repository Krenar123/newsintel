/*  The free weekly brief, and the only door into this product that
 *  is not a login.
 *
 *  Section 5: "a weekly what-happened-with-sources that a reader can
 *  forward is the cheapest way this product gets its next client,
 *  and a newsletter behind a login is not forwarded." The endpoint
 *  that serves it has been deliberately unauthenticated since it was
 *  written, and `POST /briefs/weekly/subscribe` has existed beside
 *  it with nobody to call it. So the one free thing had no page: a
 *  reader could be sent `/api/v1/briefs/weekly` and shown JSON.
 *
 *  Confirming and unsubscribing already answer with real pages,
 *  server-rendered in the subscriber's own language, with RFC 8058
 *  one-click handled. This is the missing third.
 */

import { useEffect, useState } from "react";

import { ApiError, api, type WeeklyBrief } from "./api";
import { useLanguage } from "./language";
import { LANGUAGES, LANGUAGE_NAMES } from "./i18n";

type Outcome = { kind: "pending" | "problem"; text: string } | null;

export function WeeklyBriefPage({ onSignIn }: { onSignIn: () => void }) {
  const { t, time, language, setLanguage } = useLanguage();
  const [brief, setBrief] = useState<WeeklyBrief | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "none" | "failed">(
    "loading",
  );
  const [email, setEmail] = useState("");
  const [sending, setSending] = useState(false);
  /* Unticked, and the submit stays disabled until it is ticked.
     The server refuses a request without it -- `consent` has no
     default in the schema, so a form that forgot it would 422 rather
     than sign somebody up quietly, which is how this was found. */
  const [consent, setConsent] = useState(false);
  const [outcome, setOutcome] = useState<Outcome>(null);

  /* Re-fetched when the reader switches language, because the
     brief's own sentences are rendered server-side from the stored
     facts -- switching only the chrome would leave a Macedonian
     page round an English brief, which is the thing this fixes. */
  useEffect(() => {
    let cancelled = false;
    setState("loading");
    api.weeklyBrief("mk", language)
      .then((data) => {
        if (cancelled) return;
        setBrief(data);
        setState("ready");
      })
      .catch((error) => {
        if (cancelled) return;
        // 404 is "none published yet", which is a sentence, not a
        // failure. Anything else is a failure and must not be shown
        // as "there is no brief" -- the reader would conclude the
        // thing does not exist.
        setState(error instanceof ApiError && error.status === 404 ? "none" : "failed");
      });
    return () => {
      cancelled = true;
    };
  }, [language]);

  async function subscribe(event: React.FormEvent) {
    event.preventDefault();
    if (!email.trim() || !consent || sending) return;
    setSending(true);
    setOutcome(null);
    try {
      await api.subscribeToWeeklyBrief({
        email: email.trim(), consent: true, language,
      });
      // The server answers the same way for a new address, a known
      // one and a nonsense one, on purpose: a public form that
      // distinguished them would answer "is this journalist on the
      // list?", which here is a question about somebody's politics.
      setOutcome({ kind: "pending", text: t("brief.pending") });
      setEmail("");
      setConsent(false);
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 0;
      setOutcome({
        kind: "problem",
        text:
          status === 429 ? t("brief.throttled")
          : status === 503 ? t("brief.emailOff")
          : t("brief.subscribeFailed"),
      });
    } finally {
      setSending(false);
    }
  }

  const stories = brief?.stories ?? [];

  return (
    <main className="public-brief">
      <header className="public-brief-head">
        <div className="brand">
          <div className="brand-mark login-mark">NI</div>
          <div>
            <h1>NewsIntel</h1>
            <p>{t("brief.standfirst")}</p>
          </div>
        </div>
        <div className="public-brief-chrome">
          {LANGUAGES.map((code) => (
            <button
              key={code}
              type="button"
              className={code === language ? "is-active" : ""}
              onClick={() => setLanguage(code)}
            >
              {LANGUAGE_NAMES[code]}
            </button>
          ))}
          <button type="button" className="link-button" onClick={onSignIn}>
            {t("brief.signIn")}
          </button>
        </div>
      </header>

      <section className="public-brief-body">
        {state === "loading" ? (
          <p className="empty-state">{t("brief.loading")}</p>
        ) : state === "failed" ? (
          <p className="empty-state">{t("brief.failed")}</p>
        ) : state === "none" ? (
          <p className="empty-state">{t("brief.none")}</p>
        ) : (
          <>
            <h2>{brief?.headline || brief?.title || t("brief.title")}</h2>
            {brief?.published_at ? (
              <p className="public-brief-date">
                {t("brief.published", { date: time(new Date(brief.published_at)) })}
              </p>
            ) : null}
            {brief?.opening ? <p className="public-brief-lead">{brief.opening}</p> : null}

            <ol className="public-brief-stories">
              {stories.map((story) => (
                <li key={story.cluster_id}>
                  {/* The headline links to the outlet that carried it,
                      not to us. The brief is forwarded on the strength
                      of being checkable. */}
                  {story.lead_url ? (
                    <a href={story.lead_url} target="_blank" rel="noreferrer">
                      {story.title}
                    </a>
                  ) : (
                    <span>{story.title}</span>
                  )}
                  <p className="public-brief-spread">
                    {story.lead_source ? `${story.lead_source} · ` : ""}
                    {t("brief.sources", { count: story.source_count ?? 0 })}
                    {story.spread ? ` · ${story.spread}` : ""}
                  </p>
                </li>
              ))}
            </ol>

            {brief?.disclaimer ? (
              <p className="public-brief-note">{brief.disclaimer}</p>
            ) : null}
          </>
        )}
      </section>

      <section className="public-brief-signup">
        <h3>{t("brief.subscribeTitle")}</h3>
        <form onSubmit={subscribe}>
          <label htmlFor="brief-email">{t("brief.email")}</label>
          <div className="public-brief-row">
            <input
              id="brief-email"
              type="email"
              required
              value={email}
              placeholder="name@example.com"
              onChange={(event) => setEmail(event.target.value)}
            />
            <button type="submit" disabled={sending || !consent || !email.trim()}>
              {sending ? t("brief.sending") : t("brief.subscribe")}
            </button>
          </div>
          <label className="public-brief-check">
            <input
              type="checkbox"
              checked={consent}
              onChange={(event) => setConsent(event.target.checked)}
            />
            <span>{t("brief.consent")}</span>
          </label>
        </form>
        {outcome ? (
          <p className={outcome.kind === "pending" ? "public-brief-ok" : "public-brief-problem"}>
            {outcome.text}
          </p>
        ) : null}
      </section>
    </main>
  );
}
