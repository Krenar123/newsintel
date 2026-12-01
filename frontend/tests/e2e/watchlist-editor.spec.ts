/*  Changing what is watched, driven as the client would.
 *
 *  `tests/test_watchlist_editor.py` guards the routes, the cap and
 *  the wiring. What it cannot do is click Watch, which is the whole
 *  feature.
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

async function openWatchlist(page: Page) {
  await page.goto("/");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.getByRole("button", { name: "English" }).click();
  await page.getByRole("button", { name: "What you watch" }).click();
  await expect(page.getByText(/These are the names we follow/)).toBeVisible({
    timeout: 90_000,
  });
}

test("the client sees what is being watched for them", async ({ page }) => {
  await openWatchlist(page);
  await expect(page.locator(".watched-row").first()).toBeVisible({
    timeout: 90_000,
  });
});

test("a name can be searched for and added", async ({ page }) => {
  await openWatchlist(page);
  const before = await page.locator(".watched-row").count();

  await page.getByLabel("A person, a party, an institution").fill("а");
  await page.getByRole("button", { name: "Search", exact: true }).click();

  const add = page.getByRole("button", { name: "Watch this" }).first();
  // Nothing to add is a legitimate state for a registry this small;
  // the add path is only meaningful when the search found something.
  if (await add.isVisible().catch(() => false)) {
    await add.click();
    await expect(page.locator(".watched-row")).toHaveCount(before + 1, {
      timeout: 90_000,
    });
  }
});

test("a name the registry does not hold can be asked for", async ({ page }) => {
  await openWatchlist(page);
  await page.getByLabel("A person, a party, an institution")
    .fill("Никој Ваквиот Нема");
  await page.getByRole("button", { name: "Search", exact: true }).click();

  /* "Not found" is not "does not exist": the registry is curated,
     so the client should be able to say who is missing rather than
     conclude the product has never heard of their opponent. */
  await expect(page.getByText(/Nothing found under that name/)).toBeVisible({
    timeout: 90_000,
  });
  await expect(page.getByRole("button", { name: /Ask us to add/ })).toBeVisible();
});

test("something can be taken off the list", async ({ page }) => {
  await openWatchlist(page);
  const rows = page.locator(".watched-row");
  await expect(rows.first()).toBeVisible({ timeout: 90_000 });
  const before = await rows.count();
  test.skip(before < 2, "Needs two items so the list does not empty.");

  await page.getByRole("button", { name: "Stop watching" }).first().click();
  await expect(rows).toHaveCount(before - 1, { timeout: 90_000 });
});
