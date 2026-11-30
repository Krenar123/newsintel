/*  Enrolling the second factor, on a screen.
 *
 *  The control shipped on 28 November 2026 (docs/PRODUCT_DIRECTION.md
 *  section C) and is on by default for staff and for the Defence and
 *  Campaign plans. Walked on 30 November with those defaults, both an
 *  administrator and a Defence client's press officer met the same
 *  thing: sign in, `second_factor_setup_required: true`, and 403 on
 *  every page in the product. `docs/OWNER_ACTIONS.md` 6e gave the
 *  `curl` to run. That is a reasonable instruction for the person who
 *  deployed the thing and not for a politician's press officer on the
 *  first morning of a four-hundred-euro subscription.
 *
 *  Nothing about the control changes here. It is the same three
 *  routes, with a page in front of them.
 */

import { useEffect, useState } from "react";

import { api, ApiError, type TotpSetup, type User } from "./api";

type Props = {
  user: User;
  /** Called once the code matched and the session is unlocked. */
  onEnrolled: (user: User) => void;
  onSignOut: () => void;
};

function problem(error: unknown): string {
  if (error instanceof ApiError && error.detail) return String(error.detail);
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}

export function SecondFactorSetup({ user, onEnrolled, onSignOut }: Props) {
  const [setup, setSetup] = useState<TotpSetup | null>(null);
  const [loadError, setLoadError] = useState("");
  const [code, setCode] = useState("");
  const [status, setStatus] = useState("");
  const [showSecret, setShowSecret] = useState(false);

  useEffect(() => {
    let live = true;
    api.startSecondFactor()
      .then((result) => live && setSetup(result))
      .catch((error) => live && setLoadError(problem(error)));
    return () => { live = false; };
  }, []);

  async function confirm(event: React.FormEvent) {
    event.preventDefault();
    if (code.trim().length < 6) return;
    setStatus("Checking...");
    try {
      const updated = await api.confirmSecondFactor(code.trim());
      setStatus("");
      onEnrolled(updated);
    } catch (error) {
      setStatus(problem(error));
      setCode("");
    }
  }

  return (
    <main className="login-screen onboarding-screen">
      <section className="login-hero">
        <div className="brand">
          <div className="brand-mark login-mark">NI</div>
          <div><h1>NewsIntel</h1><p>Balkan media intelligence</p></div>
        </div>
        <div>
          <p className="eyebrow">One more step, once</p>
          <h2>This account needs a code from your phone.</h2>
          <p>
            It holds who is writing about you and what you are preparing to
            say. A password on its own is one stolen laptop away from all of
            it, so this account also asks for a six-digit code that only your
            phone can produce.
          </p>
        </div>
        <p className="muted">
          Any authenticator app works — Google Authenticator, Microsoft
          Authenticator, 1Password, Aegis. You will be asked for a code each
          time you sign in, not each time you open a page.
        </p>
      </section>

      <div className="login-card onboarding-card">
        <div>
          <p className="eyebrow">Signed in as {user.email}</p>
          <h3>Scan this</h3>
        </div>

        {loadError ? (
          <p className="muted">{loadError}</p>
        ) : !setup ? (
          <p className="muted">Preparing your code...</p>
        ) : (
          <>
            {/* The server renders the square; see src/api/qrcode_svg.py.
                Inlined rather than an <img src="data:...">, so it stays
                sharp and needs no extra request. */}
            <div
              className="totp-qr"
              dangerouslySetInnerHTML={{ __html: setup.qr_svg }}
            />
            <p className="muted">
              Cannot scan?{" "}
              <button
                className="text-button"
                type="button"
                onClick={() => setShowSecret((shown) => !shown)}
              >
                {showSecret ? "Hide the key" : "Type the key instead"}
              </button>
            </p>
            {showSecret ? <code className="totp-secret">{setup.secret}</code> : null}

            <form onSubmit={confirm}>
              <label>
                The six digits your app shows now
                <input
                  value={code}
                  onChange={(event) => setCode(event.target.value.replace(/\D/g, ""))}
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  placeholder="000000"
                />
              </label>
              <button
                className="primary-button"
                type="submit"
                disabled={code.trim().length < 6}
              >
                Confirm
              </button>
            </form>
            {status ? <p className="muted">{status}</p> : null}
            <p className="muted">
              The key is shown once and never again. If you lose the phone,
              an administrator has to clear it for you.
            </p>
          </>
        )}

        <button className="text-button" type="button" onClick={onSignOut}>
          Sign out instead
        </button>
      </div>
    </main>
  );
}
