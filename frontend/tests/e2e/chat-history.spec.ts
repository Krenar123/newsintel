/*  Coming back to a conversation you already had.
 *
 *  `tests/test_chat_history.py` guards the routes and the wiring.
 *  It reads source text for "does the page restore the thread", and
 *  the one thing a source check cannot do is reload a browser.
 *
 *  The defect was exactly a reload: the conversation id lived in
 *  React state, so coming back gave an empty page and the next
 *  question opened a new conversation. Measured on the demo on
 *  1 December 2026 -- twelve stored conversations, eleven of them
 *  the same question with two messages, one per page load.
 *
 *    E2E_CLIENT_EMAIL=pr@newsintel.local
 *    E2E_CLIENT_PASSWORD=...
 */

import { expect, test, type Page } from "@playwright/test";

const EMAIL = process.env.E2E_CLIENT_EMAIL || "";
const PASSWORD = process.env.E2E_CLIENT_PASSWORD || "";

test.skip(
  !EMAIL || !PASSWORD,
  "Set E2E_CLIENT_EMAIL and E2E_CLIENT_PASSWORD to run this.",
);

/* Ask by typing, never by clicking a starter.
 *
 *  The starters only render on an empty thread -- and once this
 *  feature works the thread is hardly ever empty, so a test that
 *  clicks one passes the first time it runs against a fresh
 *  database and times out ever after. Three of these did exactly
 *  that. */
async function ask(page: Page, question: string) {
  await page.getByPlaceholder("Ask about coverage, a claim, or what to say")
    .fill(question);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  /* Waits for this question, not for a count. Counting before and
     after raced the restore: the count was taken while the stored
     thread was still arriving, so "one more than before" was one
     more than zero and the thread already had three. */
  await expect(page.locator(".turn-user").last()).toContainText(question, {
    timeout: 90_000,
  });
  await expect(page.locator(".turn-assistant").last()).toBeVisible({
    timeout: 90_000,
  });
}

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.getByRole("button", { name: "English" }).click();
  await expect(page.locator(".status-facts")).toBeVisible({ timeout: 90_000 });
}

test("a reload comes back to the conversation", async ({ page }) => {
  await signIn(page);

  const asked = "What has been said about me this week?";
  await ask(page, asked);

  await page.reload();
  await expect(page.locator(".status-facts")).toBeVisible({ timeout: 90_000 });

  // The thread, not an empty page.
  await expect(page.locator(".turn-user").last()).toContainText(asked, {
    timeout: 90_000,
  });
});

test("the restored answer still has its sources", async ({ page }) => {
  await signIn(page);
  await ask(page, "Which outlets are driving the coverage?");
  await expect(page.locator(".rail-item").first()).toBeVisible({
    timeout: 90_000,
  });

  await page.reload();
  await expect(page.locator(".status-facts")).toBeVisible({ timeout: 90_000 });

  /* The restored assistant turn says "S1" because that is what was
     written at the time. Reading citations only from this session's
     answer left the marker pointing at nothing. */
  await expect(page.locator(".rail-item").first()).toBeVisible({
    timeout: 90_000,
  });
});

test("a question after a reload continues the same conversation", async ({ page }) => {
  await signIn(page);
  await ask(page, "What has been said about me this week?");

  await page.reload();
  // Wait for the restore to settle before counting, or the count is
  // of a thread that is still arriving.
  await expect(page.locator(".turn-user").last()).toContainText(
    "What has been said about me this week?", { timeout: 90_000 },
  );
  const before = await page.locator(".turn-user").count();
  expect(before).toBeGreaterThan(0);

  /* Both turns in one thread. Before the fix the new question
     opened a conversation of its own and the earlier turns
     disappeared from the page, so the count would fall to one. */
  await ask(page, "And which outlets drove it?");
  await expect(page.locator(".turn-user")).toHaveCount(before + 1, {
    timeout: 90_000,
  });
});

test("earlier conversations can be opened", async ({ page }) => {
  await signIn(page);
  await ask(page, "Has this come up before?");
  // A second thread, so there is an earlier one to go back to.
  await page.getByRole("button", { name: "New conversation" }).click();
  await ask(page, "Which outlets mentioned me?");

  const earlier = page.locator("details.earlier");
  await expect(earlier).toBeVisible({ timeout: 90_000 });
  await earlier.locator("summary").click();

  const first = earlier.locator("li .link-button").first();
  await expect(first).toBeVisible();
  const title = (await first.textContent())?.trim() ?? "";
  await first.click();

  await expect(page.locator(".turn-user").first()).toContainText(title, {
    timeout: 90_000,
  });
});
