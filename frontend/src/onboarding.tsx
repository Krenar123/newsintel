/*  Becoming a client, on one screen.
 *
 *  docs/PRODUCT_DIRECTION.md section E: sign up, say what you are,
 *  pick what to watch, and see the first brief immediately. Walked on
 *  29 November 2026, none of the first three steps existed in the
 *  product at all -- an operator created the account, typed the
 *  watchlist, and the "dashboard type" cards on the login screen were
 *  a description of what the user would see, granting nothing.
 *
 *  Three steps and no more. The order matters: what you are decides
 *  what the account starts with, so it is asked before the password
 *  and long before anything is watched. Picking what to watch happens
 *  here rather than on a settings page nobody opens, because a
 *  watchlist with nothing on it is a dashboard with nothing on it, and
 *  the whole point of the corpus is that day one does not have to look
 *  like that.
 */

import { useEffect, useMemo, useState } from "react";

import {
  api,
  ApiError,
  type ClientTypeChoice,
  type Entity,
  type InvitationPreview,
  type OnboardingResult,
  type User,
} from "./api";

type Props = {
  token: string;
  onDone: (user: User) => void;
  /** Dropping the token out of the address bar after it is spent, so a
   *  reload does not land on "this link is not valid". */
  onClearToken: () => void;
};

const TYPE_LABELS: Record<string, string> = {
  political_figure: "A political figure",
  political_party: "A party",
  pr_agency: "A PR or communications agency",
  journalist: "A newsroom or reporter",
  media_analyst: "A media analyst",
  business_risk: "A company watching political risk",
  diaspora: "A reader abroad",
};

const FEATURE_LABELS: Record<string, string> = {
  response_assistant: "the response assistant",
  response_draft: "response drafts",
  press_brief: "press-conference briefs",
  campaign_war_room: "the campaign war room",
};

function featurePhrase(names: string[]): string {
  const words = names.map((name) => FEATURE_LABELS[name] ?? name);
  if (words.length <= 1) return words.join("");
  return `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

function problem(error: unknown): string {
  if (error instanceof ApiError && error.detail) return String(error.detail);
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}

export function OnboardingScreen({ token, onDone, onClearToken }: Props) {
  const [invitation, setInvitation] = useState<InvitationPreview | null>(null);
  const [loadError, setLoadError] = useState("");

  const [choice, setChoice] = useState<ClientTypeChoice | null>(null);
  const [name, setName] = useState("");
  const [contactName, setContactName] = useState("");
  const [password, setPassword] = useState("");
  const [status, setStatus] = useState("");
  const [account, setAccount] = useState<OnboardingResult | null>(null);

  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Entity[]>([]);
  const [searching, setSearching] = useState(false);
  const [watched, setWatched] = useState<string[]>([]);
  const [requested, setRequested] = useState<string[]>([]);
  const [pickError, setPickError] = useState("");

  useEffect(() => {
    let live = true;
    api.invitationPreview(token)
      .then((preview) => {
        if (!live) return;
        setInvitation(preview);
        setName(preview.organisation_name ?? "");
      })
      .catch((error) => live && setLoadError(problem(error)));
    return () => { live = false; };
  }, [token]);

  const withheld = useMemo(
    () => (choice?.withholds?.length ? featurePhrase(choice.withholds) : ""),
    [choice],
  );

  async function signUp(event: React.FormEvent) {
    event.preventDefault();
    if (!choice || !name.trim() || !password) return;
    setStatus("Creating your account...");
    try {
      const result = await api.acceptInvitation(token, {
        name: name.trim(),
        contact_name: contactName.trim() || undefined,
        client_type: choice.value,
        password,
      });
      localStorage.setItem("newsintel_token", result.access_token);
      localStorage.setItem("newsintel_user", JSON.stringify(result.user));
      setAccount(result);
      setStatus("");
      onClearToken();
    } catch (error) {
      setStatus(problem(error));
    }
  }

  async function search(event: React.FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setPickError("");
    try {
      const params = new URLSearchParams({ q: query.trim(), limit: "8" });
      setResults(await api.entities(params));
    } catch (error) {
      setPickError(problem(error));
    } finally {
      setSearching(false);
    }
  }

  async function watch(entity: Entity) {
    if (!account) return;
    setPickError("");
    try {
      await api.createWatchlistItem(account.client.id, {
        item_type: "entity",
        label: entity.name,
        value: entity.name,
        entity_id: entity.id,
        priority: 1,
      });
      setWatched((current) => [...current, entity.name]);
    } catch (error) {
      setPickError(problem(error));
    }
  }

  async function requestMissing() {
    if (!account || !query.trim()) return;
    setPickError("");
    try {
      await api.requestEntity(account.client.id, { name: query.trim() });
      setRequested((current) => [...current, query.trim()]);
      setQuery("");
      setResults([]);
    } catch (error) {
      setPickError(problem(error));
    }
  }

  if (loadError) {
    return (
      <main className="login-screen onboarding-screen">
        <section className="login-hero">
          <div className="brand">
            <div className="brand-mark login-mark">NI</div>
            <div><h1>NewsIntel</h1><p>Balkan media intelligence</p></div>
          </div>
          <div>
            <h2>This link does not open an account.</h2>
            <p>
              {loadError} Invitations are good for a fortnight and can only be
              used once. Ask whoever sent it for a new one.
            </p>
          </div>
        </section>
      </main>
    );
  }

  if (!invitation) {
    return (
      <main className="login-screen onboarding-screen">
        <section className="login-hero"><p className="muted">Opening...</p></section>
      </main>
    );
  }

  /* Step three. The account exists and is signed in; what is left is
     giving it something to watch. */
  if (account) {
    const nothingYet = watched.length === 0 && requested.length === 0;
    return (
      <main className="login-screen onboarding-screen">
        <section className="login-hero">
          <div className="brand">
            <div className="brand-mark login-mark">NI</div>
            <div><h1>NewsIntel</h1><p>Balkan media intelligence</p></div>
          </div>
          <div>
            <p className="eyebrow">Step 2 of 2</p>
            <h2>What should we watch for {account.client.name}?</h2>
            <p>
              Search for a name. Everything already written about it is in the
              corpus, so your first brief covers the history rather than
              starting from today.
            </p>
          </div>
          {account.identity_verification_needed ? (
            <p className="muted">
              Drafting a statement in your own name needs us to establish that
              this account is yours. Watching, alerts and search do not; we
              will be in touch about the rest.
            </p>
          ) : null}
        </section>

        <div className="login-card onboarding-card">
          <form onSubmit={search}>
            <label>
              Name
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="A politician, a party, a company"
              />
            </label>
            <button className="primary-button" type="submit" disabled={searching}>
              {searching ? "Searching..." : "Search"}
            </button>
          </form>

          {results.length ? (
            <ul className="onboarding-results">
              {results.map((entity) => (
                <li key={entity.id}>
                  <span>
                    <strong>{entity.name}</strong>
                    <em>{entity.entity_type}</em>
                  </span>
                  <button
                    className="text-button"
                    type="button"
                    disabled={watched.includes(entity.name)}
                    onClick={() => watch(entity)}
                  >
                    {watched.includes(entity.name) ? "Watching" : "Watch"}
                  </button>
                </li>
              ))}
            </ul>
          ) : null}

          {query.trim() && !searching && results.length === 0 ? (
            <p className="muted">
              Nothing by that name yet.{" "}
              <button className="text-button" type="button" onClick={requestMissing}>
                Ask us to add "{query.trim()}"
              </button>{" "}
              — we will match the text meanwhile, so you see coverage straight
              away.
            </p>
          ) : null}

          {watched.length ? (
            <p className="muted">Watching: {watched.join(", ")}.</p>
          ) : null}
          {requested.length ? (
            <p className="muted">
              Asked for: {requested.join(", ")}. Matching on the text until we
              have looked.
            </p>
          ) : null}
          {pickError ? <p className="muted">{pickError}</p> : null}

          <button
            className="primary-button"
            type="button"
            onClick={() => onDone(account.user)}
          >
            {nothingYet ? "Skip for now" : "Open my dashboard"}
          </button>
        </div>
      </main>
    );
  }

  /* Steps one and two: who you are, and the password that is yours. */
  return (
    <main className="login-screen onboarding-screen">
      <section className="login-hero">
        <div className="brand">
          <div className="brand-mark login-mark">NI</div>
          <div><h1>NewsIntel</h1><p>Balkan media intelligence</p></div>
        </div>
        <div>
          <p className="eyebrow">Step 1 of 2</p>
          <h2>What kind of account is this?</h2>
          <p>
            It decides what the account starts with, so it is worth getting
            right. We can change it later; it is not a label.
          </p>
        </div>
        <div className="demo-login-grid">
          {invitation.choices.map((option) => (
            <button
              className={`demo-login-card ${choice?.value === option.value ? "is-active" : ""}`}
              type="button"
              key={option.value}
              onClick={() => setChoice(option)}
            >
              <span>{option.value.replace(/_/g, " ")}</span>
              <strong>{TYPE_LABELS[option.value] ?? option.value}</strong>
              <p>{option.blurb}</p>
            </button>
          ))}
        </div>
      </section>

      <form className="login-card onboarding-card" onSubmit={signUp}>
        <div>
          <p className="eyebrow">Invited as {invitation.email}</p>
          <h3>{choice ? TYPE_LABELS[choice.value] ?? choice.value : "Pick one first"}</h3>
          {withheld ? (
            <p className="muted">
              This kind of account does not include {withheld}. Those are for
              accounts that speak in their own name.
            </p>
          ) : (
            <p className="muted">
              Your sign-in is this address. The password is yours; nobody here
              can read it.
            </p>
          )}
        </div>
        <label>
          Account name
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="The office, party, newsroom or person"
          />
        </label>
        <label>
          Your name
          <input
            value={contactName}
            onChange={(event) => setContactName(event.target.value)}
            placeholder="Who is signing in"
          />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            placeholder="At least 12 characters"
          />
        </label>
        <button
          className="primary-button"
          type="submit"
          disabled={!choice || !name.trim() || password.length < 12}
        >
          Create account
        </button>
        {status ? <p className="muted">{status}</p> : null}
      </form>
    </main>
  );
}
