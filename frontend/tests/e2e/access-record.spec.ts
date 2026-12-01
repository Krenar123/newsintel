/*  Who opened your file, driven as the client would.
 *
 *  `tests/test_access_record.py` guards the route, the NULL filter,
 *  the two totals and the wording. It reads source text for "is the
 *  page there", and a source check cannot tell a rendered component
 *  from one behind a condition that is never true -- the gap that
 *  survived every mutation on the notifications screen until a
 *  browser test closed it.
 *
 *  Needs the demo seeded with a staff read against the signed-in
 *  client, which `scripts/seed_demo_access.py --apply` writes.
 *
 *    E2E_CLIENT_EMAIL=pr@newsintel.local
 *    E2E_CLIENT_PASSWORD=...
 */

import { expect, test } from "@playwright/test";

const EMAIL = process.env.E2E_CLIENT_EMAIL || "";
const PASSWORD = process.env.E2E_CLIENT_PASSWORD || "";

test.skip(
  !EMAIL || !PASSWORD,
  "Set E2E_CLIENT_EMAIL and E2E_CLIENT_PASSWORD to run this.",
);

async function openRecord(page: import("@playwright/test").Page) {
  await page.goto("/");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.getByRole("button", { name: "English" }).click();
  await page.getByRole("button", { name: "Who opened your file" }).click();
}

test("the client can reach their own access record", async ({ page }) => {
  await openRecord(page);
  await expect(page.getByText(/Every time somebody at NewsIntel/)).toBeVisible();
});

test("a read by somebody else is named, not described as a route", async ({ page }) => {
  await openRecord(page);
  // The record stores "/api/v1/clients/{client_id}/dashboard". That is
  // how we fetched it, not what a person opened.
  await expect(page.getByText(/\/api\/v1\//)).toHaveCount(0);
  await expect(page.getByText(/your dashboard|your cases|your conversation/).first())
    .toBeVisible();
});

test("the client's own reads are one line, not the page", async ({ page }) => {
  await openRecord(page);
  // Measured on the demo: 676 recorded reads, all the client's own.
  // If those were listed, this page would be hundreds of rows long.
  await expect(page.getByText(/You opened your own account \d+ times/)).toBeVisible();
  const rows = await page.locator(".access-row").count();
  expect(rows).toBeLessThan(50);
});

test("a refused attempt is visible and marked", async ({ page }) => {
  await openRecord(page);
  await expect(page.getByText("refused").first()).toBeVisible();
});
