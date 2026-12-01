/*  The one client screen, driven as each kind of account.
 *
 *  What this needs of its environment, learned the hard way on
 *  1 December 2026 when Playwright's browsers were installed and
 *  this spec ran for the first time since it was written:
 *
 *  - An admin account. `scripts/setup_db.py --seed` creates it;
 *    `seed_demo_users.py` alone does not, so `--seed` matters.
 *  - The second factor off. It defaults **on** for staff and for the
 *    Defence and Campaign plans, and a browser test has no
 *    authenticator, so four of these accounts land on the enrolment
 *    screen and never reach a dashboard. The `api-demo` entry in
 *    `.claude/launch.json` sets REQUIRE_SECOND_FACTOR_FOR_STAFF=false
 *    and an empty REQUIRE_SECOND_FACTOR_FOR_PLANS. That the defaults
 *    divert those accounts correctly is `second-factor.spec.ts`'s
 *    job and `tests/test_enrolment_screen.py`'s, not this file's.
 */

import { expect, test, type Page } from "@playwright/test";

const API_URL = process.env.E2E_API_URL || "http://127.0.0.1:8000";

/* No workspace to pick any more. The seven "choose dashboard type"
   cards went on 30 November 2026: the login cannot act on the
   answer -- what an account is was decided when it was created --
   and the same question is asked during onboarding, where it sets
   what the account starts with. The `workspace` argument stays in
   the cases below as the name of what each account should land on. */
async function signIn(page: Page, email: string, password: string) {
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  /* Every assertion below is written in English, and a client
     account opens the dashboard in its own language -- Macedonian
     for a Macedonian client, which is the point of gap D. This file
     was written before that shipped and had never been run, so
     nothing said the two had stopped agreeing. Ask for English
     rather than assume it. */
  await page.getByRole("button", { name: "English" }).click();
}

test("the login asks for credentials and nothing else", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("button", { name: "Sign In" })).toBeVisible();
  await expect(page.getByLabel("Email")).toBeVisible();
  // No client is named on a page anybody can reach.
  await expect(page.getByText("Христијан Мицкоски")).toHaveCount(0);
  // And no "what are you" question. It is asked during onboarding,
  // after the account exists, where the answer decides what the
  // account starts with.
  for (const workspace of [
    "Defense Desk", "Party War Room", "Research Desk", "Analyst Console",
    "Daily Digest", "Client Desk", "Platform Control Room",
  ]) {
    await expect(page.getByText(workspace, { exact: true })).toHaveCount(0);
  }
});

/* Every client account lands on the same screen. That is the whole
   change of 27 November 2026: five persona workspaces, each with its
   own heading, metric strip and tab bar, became one chat-first
   dashboard (docs/PRODUCT_DIRECTION.md section 1). A persona-shaped
   screen coming back is what these fail on. */
const clientAccounts = [
  { email: "figure@newsintel.local", workspace: "Defense Desk" },
  { email: "party@newsintel.local", workspace: "Party War Room" },
  { email: "pr@newsintel.local", workspace: "PR Agency" },
  { email: "journalist@newsintel.local", workspace: "Research Desk" },
  { email: "media@newsintel.local", workspace: "Analyst Console" },
  { email: "diaspora@newsintel.local", workspace: "Daily Digest" },
];

for (const account of clientAccounts) {
  test(`${account.workspace} lands on the one client screen`, async ({ page }) => {
    await signIn(page, account.email, "Demo123!");

    // The conversation is the page.
    await expect(
      page.getByPlaceholder("Ask about coverage, a claim, or what to say"),
    ).toBeVisible({ timeout: 90_000 });
    await expect(page.getByRole("button", { name: "Ask", exact: true })).toBeVisible();

    // And the furniture that made it read as generated is not.
    await expect(page.getByRole("heading", { name: "My Dashboard" })).toHaveCount(0);
    await expect(page.getByText("News intelligence", { exact: true })).toHaveCount(0);
    await expect(page.getByText("Coverage window", { exact: true })).toHaveCount(0);
    await expect(page.getByText("Next move", { exact: true })).toHaveCount(0);
    await expect(page.getByText("Success signal", { exact: true })).toHaveCount(0);
  });
}

test("the status line reports today rather than a strip of tiles", async ({ page }) => {
  await signIn(page, "figure@newsintel.local", "Demo123!");

  const status = page.locator(".status-facts");
  await expect(status).toBeVisible({ timeout: 90_000 });
  // A weekday and a month, which is what a line about today opens with.
  await expect(status).toContainText(
    /(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)/,
  );
  // The window control is part of the line, not a labelled bar above it.
  await page.getByRole("button", { name: "7d", exact: true }).click();
  await expect(page.getByRole("button", { name: "7d", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(status).toContainText("in 7 days");
});

test("every control on the status row can actually be clicked", async ({ page }) => {
  /* The test above clicks 7d and passed while 90d was dead.
     The refresh button is pulled down onto the status line's row and
     both are flush right, so at 1280px refresh spanned x 1210-1254
     and 90d spanned x 1216-1254 -- the same pixels. A client could
     not select their widest window, and the button looked fine.

     Clicking each one would also catch it, but this says why it
     failed rather than only that it did, and it covers the whole
     row rather than whichever control someone remembered. */
  await signIn(page, "pr@newsintel.local", "Demo123!");
  await expect(page.locator(".status-facts")).toBeVisible({ timeout: 90_000 });

  const blocked = await page.evaluate(() => {
    const row = document.querySelector(".status-line");
    const bar = document.querySelector(".topbar-quiet");
    const controls = [
      ...Array.from(row?.querySelectorAll("button") ?? []),
      ...Array.from(bar?.querySelectorAll("button") ?? []),
    ];
    return controls
      .map((control) => {
        const box = control.getBoundingClientRect();
        if (!box.width || !box.height) return null;
        const over = document.elementFromPoint(
          box.left + box.width / 2,
          box.top + box.height / 2,
        );
        if (over === control || control.contains(over)) return null;
        return {
          label: (control.textContent || control.getAttribute("aria-label") || "?").trim(),
          covered: over ? `${over.tagName}.${(over as HTMLElement).className}` : "nothing",
        };
      })
      .filter(Boolean);
  });

  expect(blocked).toEqual([]);
});

test("an answer arrives in the thread with its sources beside it", async ({ page }) => {
  await signIn(page, "figure@newsintel.local", "Demo123!");

  const starter = page.locator(".starter").first();
  await expect(starter).toBeVisible({ timeout: 90_000 });
  const asked = (await starter.textContent())?.trim() ?? "";
  await starter.click();

  // The question the reader clicked is in the thread, not left in the box.
  await expect(page.locator(".turn-user")).toContainText(asked, { timeout: 90_000 });
  await expect(page.getByPlaceholder("Ask about coverage, a claim, or what to say"))
    .toHaveValue("");
  await expect(page.locator(".turn-assistant").last()).toBeVisible();
  // The sourced promise, made clickable.
  await expect(page.locator(".rail-item").first()).toBeVisible({ timeout: 90_000 });
});

test("the client screen fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await signIn(page, "figure@newsintel.local", "Demo123!");

  await expect(page.locator(".status-facts")).toBeVisible({ timeout: 90_000 });
  const horizontalOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(horizontalOverflow).toBe(false);
});

test("a client can still reach their risks, cases and saved briefs", async ({ page }) => {
  await signIn(page, "figure@newsintel.local", "Demo123!");

  await page.getByRole("button", { name: "Alerts", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Needs attention" })).toBeVisible({
    timeout: 90_000,
  });

  await page.getByRole("button", { name: "Cases & briefs", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Cases", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Saved briefs" })).toBeVisible();
});

test("admin sees audited legal review controls", async ({ page }) => {
  await signIn(page, "admin@newsintel.local", "ChangeMe123!");
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await page.getByRole("button", { name: "Admin", exact: true }).click();

  await expect(page.getByRole("heading", { name: "Attack Review Queue", exact: true })).toBeVisible({ timeout: 90_000 });
  await expect(page.getByRole("heading", { name: "Legal Readiness", exact: true })).toBeVisible({ timeout: 90_000 });
  await page.getByRole("button", { name: "Review decision" }).first().click();
  await expect(page.getByText("Audited Legal Review", { exact: true })).toBeVisible();
  await expect(page.getByText("Lawyer verification requires a matching counsel assignment", { exact: false })).toBeVisible();
});

test("admin can save and reopen a filtered bilingual search", async ({ page }) => {
  await signIn(page, "admin@newsintel.local", "ChangeMe123!");
  await page.getByRole("button", { name: "Articles", exact: true }).click();

  await page.getByLabel("Search people, topics, and articles").fill("makedonija");
  await page.getByLabel("Saved search name").fill("Macedonia coverage");
  await page.getByRole("button", { name: "Save current search" }).click();
  await expect(page.getByText("Search saved privately.")).toBeVisible({ timeout: 30_000 });

  await page.getByRole("button", { name: "Macedonia coverage makedonija", exact: true }).last().click();
  await expect(page.getByLabel("Search people, topics, and articles")).toHaveValue("makedonija");
  await page.getByRole("button", { name: "Delete Macedonia coverage" }).last().click();
  await expect(page.getByText("Saved search removed.")).toBeVisible();
});

test("non-admin accounts cannot access the legal review queue", async ({ request }) => {
  const login = await request.post(`${API_URL}/api/v1/auth/login`, {
    data: { email: "analyst@newsintel.local", password: "Demo123!" },
  });
  expect(login.ok()).toBe(true);
  const token = (await login.json()).access_token;

  const queue = await request.get(`${API_URL}/api/v1/admin/legal/review-queue?country_code=mk`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(queue.status()).toBe(403);
});

test("client accounts cannot open another client's workspace data", async ({ request }) => {
  const login = await request.post(`${API_URL}/api/v1/auth/login`, {
    data: { email: "party@newsintel.local", password: "Demo123!" },
  });
  expect(login.ok()).toBe(true);
  const session = await login.json();
  const ownClientId = session.user.client_id as number;
  const otherClientId = ownClientId === 1 ? 2 : 1;

  const ownDashboard = await request.get(
    `${API_URL}/api/v1/clients/${ownClientId}/dashboard`,
    { headers: { Authorization: `Bearer ${session.access_token}` } },
  );
  expect(ownDashboard.ok()).toBe(true);

  const otherDashboard = await request.get(
    `${API_URL}/api/v1/clients/${otherClientId}/dashboard`,
    { headers: { Authorization: `Bearer ${session.access_token}` } },
  );
  expect(otherDashboard.status()).toBe(403);
});
