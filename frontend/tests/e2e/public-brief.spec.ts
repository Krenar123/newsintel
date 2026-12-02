/*  The free weekly brief, read by somebody with no account.
 *
 *  `tests/test_public_brief_page.py` guards the routes, the consent
 *  field and the wiring. It cannot open the page signed out, which
 *  is the whole claim being made: this is the one address here that
 *  is not a login, and a newsletter behind one is not forwarded.
 *
 *  Needs a published brief. `POST /api/v1/admin/briefs/weekly`
 *  writes one, or the scheduler does on Sunday.
 */

import { expect, test } from "@playwright/test";

test.use({ storageState: { cookies: [], origins: [] } });

test("the brief opens with no account at all", async ({ page }) => {
  await page.goto("/brief");

  /* No sign-in form, and no redirect to one. Asserted on the form
     and not on the words "Sign In": Playwright matches a role name
     as a case-insensitive substring, and this page has an "Already
     a client? Sign in" link on purpose, which satisfied a check for
     the login button and made this pass for the wrong reason. */
  await expect(page.getByLabel("Password")).toHaveCount(0);
  await expect(page.locator(".login-screen")).toHaveCount(0);
  await expect(page.getByText(/Free, once a week/)).toBeVisible({
    timeout: 90_000,
  });
  expect(new URL(page.url()).pathname).toBe("/brief");
});

test("consent is a box that starts unticked", async ({ page }) => {
  await page.goto("/brief");
  const box = page.locator(".public-brief-check input");
  await expect(box).toBeVisible({ timeout: 90_000 });

  /* A pre-ticked box is not consent under the ЗЗЛП any more than it
     is under the GDPR, and the schema has no default for the field
     for that reason. */
  await expect(box).not.toBeChecked();
  await expect(page.getByRole("button", { name: /Send it to me/ })).toBeDisabled();

  await page.getByLabel("Your email address").fill("reader@example.com");
  await expect(page.getByRole("button", { name: /Send it to me/ })).toBeDisabled();

  await box.check();
  await expect(page.getByRole("button", { name: /Send it to me/ })).toBeEnabled();
});

test("the page reads in Macedonian", async ({ page }) => {
  await page.goto("/brief");
  await page.getByRole("button", { name: "Македонски" }).click();
  await expect(page.getByText(/Бесплатно, еднаш неделно/)).toBeVisible({
    timeout: 90_000,
  });
});

test("there is a way through to signing in", async ({ page }) => {
  await page.goto("/brief");
  await page.getByRole("button", { name: /Already a client/ }).click();
  await expect(page.getByRole("button", { name: "Sign In" })).toBeVisible({
    timeout: 90_000,
  });
});
