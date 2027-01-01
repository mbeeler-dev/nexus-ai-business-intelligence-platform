import { expect, test } from "@playwright/test";

import { openAsOwner, openDemo } from "./helpers";

test("visitors can read the test results but not start a test", async ({ page }) => {
  await openDemo(page);
  await page.getByRole("link", { name: "AI Observatory" }).click();
  await expect(page.getByTestId("test-score")).toContainText(/\d+ of \d+ passed/);
  await expect(page.getByRole("button", { name: /^Test / })).toHaveCount(0);
  await page.getByText("Every question and answer").click();
  await page.getByRole("radio", { name: "To review" }).click();
  await expect(page.getByText("Needs human review").first()).toBeVisible();
  await expect(page.getByText("the demo doesn't show them")).toBeVisible();
});

test("the owner runs the test, and real questions are counted", async ({ page }) => {
  await openAsOwner(page);
  await page.goto("/assistant");
  await page.getByRole("textbox").first().fill("What was revenue last quarter?");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("reply").last()).toBeVisible();
  await page.goto("/observatory");
  await expect(page.getByTestId("succeeded")).toHaveText(/%/);
  await page.getByRole("button", { name: "Show Work per day as a table" }).click();
  await expect(page.getByRole("columnheader", { name: "Tokens" }).first()).toBeVisible();

  const shown = page.getByTestId("tests").getByRole("button", { name: /^Show the test/ });
  const before = await shown.count();
  await page.getByRole("button", { name: "Test the fixed rules" }).click();
  await expect(page.getByRole("status")).toContainText("Testing the fixed rules");
  await expect(page.getByRole("button", { name: "Test the fixed rules" })).toBeVisible({
    timeout: 60_000,
  });
  // The list ends at twenty tests.
  await expect(shown).toHaveCount(Math.min(before + 1, 20));
});

test("pages refuse scripts that are not their own", async ({ page }) => {
  const response = await page.goto("/login");
  expect(response?.headers()["content-security-policy"]).toMatch(/script-src 'self' 'nonce-/);
  const ran = await page.evaluate(() => {
    document.body.insertAdjacentHTML("beforeend", '<img src="/nope" onerror="window.hacked = 1">');
    return new Promise((done) => setTimeout(() => done("hacked" in window), 500));
  });
  expect(ran).toBe(false);
});

test("the observatory fits a phone @mobile", async ({ page }) => {
  await openDemo(page);
  await page.goto("/observatory");
  await expect(page.getByTestId("test-score")).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBe(0);
});
