/*  Enrolling a second factor, driven as a person would.
 *
 *  tests/test_enrolment_screen.py guards the pieces -- the flag, the
 *  square, the wording the screen matches on, and that App imports
 *  and renders the screen. It reads source text for the last of
 *  those, because pytest has no renderer, and a source check cannot
 *  tell you the flow works. This can.
 *
 *  It needs an API started with the second factor on and an account
 *  that owes one, which the suite's usual demo fixtures do not give,
 *  so it skips rather than fails when the environment is not set:
 *
 *    E2E_TOTP_EMAIL=press@demo.test
 *    E2E_TOTP_PASSWORD=...
 *    E2E_TOTP_CODE_URL=http://127.0.0.1:9009/code   (a helper that
 *      returns a current code for that account)
 *
 *  A code cannot be typed from a fixture: it changes every thirty
 *  seconds, so whoever runs this supplies a way to fetch one.
 */

import { expect, test } from "@playwright/test";

const EMAIL = process.env.E2E_TOTP_EMAIL || "";
const PASSWORD = process.env.E2E_TOTP_PASSWORD || "";
const CODE_URL = process.env.E2E_TOTP_CODE_URL || "";

test.skip(
  !EMAIL || !PASSWORD || !CODE_URL,
  "Set E2E_TOTP_EMAIL, E2E_TOTP_PASSWORD and E2E_TOTP_CODE_URL to run this.",
);

async function currentCode(): Promise<string> {
  const response = await fetch(CODE_URL);
  return (await response.text()).trim();
}

test("an account that owes a second factor is shown how to enrol", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign In" }).click();

  // Not the product, and not an error: the enrolment screen.
  await expect(
    page.getByRole("heading", { name: /needs a code from your phone/i }),
  ).toBeVisible({ timeout: 30_000 });
  // A square a camera can read, not a URI to copy.
  await expect(page.locator(".totp-qr svg")).toBeVisible();
  // And a way through for somebody who cannot scan it.
  await page.getByRole("button", { name: /type the key instead/i }).click();
  await expect(page.locator(".totp-secret")).toBeVisible();
});

test("the code unlocks the session it was entered in", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.locator(".totp-qr svg")).toBeVisible({ timeout: 30_000 });

  await page.getByLabel(/six digits/i).fill(await currentCode());
  await page.getByRole("button", { name: "Confirm" }).click();

  // Straight into the product. No second sign-in: the session that
  // enrolled is proved by the act of enrolling.
  await expect(page.getByRole("button", { name: "Sign out" }))
    .toBeVisible({ timeout: 60_000 });
});

test("a reload part-way through comes back to the enrolment screen", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.locator(".totp-qr svg")).toBeVisible({ timeout: 30_000 });

  await page.reload();

  // Not the product with every panel refused, which is where a
  // stored token used to land.
  await expect(
    page.getByRole("heading", { name: /needs a code from your phone/i }),
  ).toBeVisible({ timeout: 30_000 });
});

test("signing in afterwards asks for the code, and only then", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);

  // The box is not there before the server asks for it: most
  // accounts do not carry a factor and should not be shown a field
  // they cannot fill.
  await expect(page.getByLabel(/authenticator code/i)).toHaveCount(0);

  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByLabel(/authenticator code/i))
    .toBeVisible({ timeout: 30_000 });

  await page.getByLabel(/authenticator code/i).fill(await currentCode());
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByRole("button", { name: "Sign out" }))
    .toBeVisible({ timeout: 60_000 });
});
