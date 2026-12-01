/*  What the alerts found, driven as the client would.
 *
 *  `tests/test_notifications_screen.py` guards the pieces: that all
 *  three routes have callers, that the matched count and not the
 *  sample length is the headline number, that a client may now open
 *  the history and mark a finding read, and that another client may
 *  not. It reads source text for "is the panel on the page", because
 *  pytest has no renderer -- and a source check cannot tell a
 *  rendered component from one sitting behind a condition that is
 *  never true. Wrapping the panel in `{false ? ... : null}` passes
 *  every one of those tests. This is the test that does not.
 *
 *  It needs a demo API and an account with at least one unread
 *  finding, which the usual fixtures do not create, so it skips
 *  rather than fails when the environment is not set:
 *
 *    E2E_CLIENT_EMAIL=pr@newsintel.local
 *    E2E_CLIENT_PASSWORD=...
 *
 *  `scripts/seed_demo_alerts.py --apply` writes them, and writes
 *  more than one on purpose: marking a finding read is one of the
 *  things checked here, so each project this suite runs under
 *  consumes one.
 *
 *  It drives the dashboard in English by clicking the language
 *  switch first. A fresh client session opens in the account's own
 *  language -- Macedonian for a Macedonian client -- which is
 *  correct, and which is also how this spec found that the panel
 *  was the one English thing on a Macedonian page.
 */

import { expect, test } from "@playwright/test";

const EMAIL = process.env.E2E_CLIENT_EMAIL || "";
const PASSWORD = process.env.E2E_CLIENT_PASSWORD || "";

test.skip(
  !EMAIL || !PASSWORD,
  "Set E2E_CLIENT_EMAIL and E2E_CLIENT_PASSWORD to run this.",
);

async function openAlerts(page: import("@playwright/test").Page) {
  await page.goto("/");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  // The account opens in its own language; these assertions are
  // written in English, so say so rather than depending on it.
  await page.getByRole("button", { name: "English" }).click();
  await page.getByRole("button", { name: "Alerts", exact: true }).click();
}

test("the client is shown what their alerts found", async ({ page }) => {
  await openAlerts(page);
  // The panel is on the page, not merely in the bundle.
  await expect(
    page.getByRole("heading", { name: "What your alerts found" }),
  ).toBeVisible();
  // And it says how many matched, not how many are listed below it.
  // Several findings are listed, so this is deliberately the first.
  await expect(page.getByText(/\d+ articles? matched/).first()).toBeVisible();
});

test("a finding can be marked read and leaves the list", async ({ page }) => {
  await openAlerts(page);
  const first = page.getByRole("button", { name: "Mark read" }).first();
  await expect(first).toBeVisible();
  const before = await page.getByRole("button", { name: "Mark read" }).count();

  await first.click();

  // The route that answered 403 until 1 December 2026. If it refuses,
  // the row stays and this never settles.
  await expect(page.getByRole("button", { name: "Mark read" })).toHaveCount(
    before - 1,
  );
});

test("a rule shows its own history, and names a sample as one", async ({ page }) => {
  await openAlerts(page);
  await page.getByRole("button", { name: "What it found" }).first().click();
  await expect(page.getByText("Hide what it found")).toBeVisible();

  /* The sample clause is asserted here rather than on the unread
     list because the history keeps every finding, read or not.
     Marking one read is checked in another test in this file, and
     the suite runs under two projects against one database, so an
     assertion pinned to a particular unread row passes on the first
     project and fails on the second. That is a flake, and a flake
     in a test about under-reporting is worse than no test. */
  await expect(
    page.getByText(/12 articles matched; the 3 below are a sample/),
  ).toBeVisible();
});

test("the rule is written in words, not in its own JSON", async ({ page }) => {
  await openAlerts(page);
  // The client's own Alerts page printed JSON.stringify(criteria) --
  // braces, quotes and the internal client_id -- to the person being
  // monitored.
  await expect(page.getByText(/"keywords":\[/)).toHaveCount(0);
  await expect(page.getByText(/client_id/)).toHaveCount(0);
});
