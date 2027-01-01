import { expect, test } from "@playwright/test";

import { openAsOwner, openDemo } from "./helpers";

const HEADER =
  "company,contact_email,source,industry,vehicle_count,engagement_visits,created_on,estimated_value";

test("no service claims to be connected, and a bad key is refused", async ({ page }) => {
  await openAsOwner(page);
  await page.goto("/integrations");
  const services = page.getByTestId(/^service-/);
  await expect(services).toHaveCount(8);
  await expect(services.filter({ hasText: "Not connected" })).toHaveCount(8);

  // The answer a real service gives to a wrong key, without calling one from a test.
  await page.route("**/api/v1/integrations/stripe", (route) =>
    route.fulfill({ status: 400, json: { detail: "Stripe did not accept the key." } }),
  );
  await page.getByTestId("service-stripe").getByRole("button", { name: "Connect" }).click();
  const sheet = page.getByRole("dialog");
  await sheet.getByRole("textbox").or(sheet.locator("input[type=password]")).first().fill("wrong");
  await sheet.getByRole("button", { name: "Test and connect" }).click();
  await expect(sheet.getByText("Stripe did not accept the key.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(services.filter({ hasText: "Not connected" })).toHaveCount(8);
});

test("a file with a mistake is explained, and a correct one is previewed", async ({ page }) => {
  await openAsOwner(page);
  await page.goto("/integrations");
  const card = page.getByTestId("csv-import");
  const choose = (body: string) =>
    card.locator("input[type=file]").setInputFiles({
      name: "leads.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(`${HEADER}\n${body}\n`),
    });
  const preview = page.getByTestId("import-preview");
  await choose("Example Garage,not-an-email,Referral,Repair shop,4,2,2026-11-20,900");
  await expect(preview).toContainText("1 with a problem");
  await expect(preview).toContainText("Line 2");
  await expect(preview.getByRole("button", { name: /Import/ })).toHaveCount(0);

  const { columns, example } = (
    await (await page.request.get("/api/v1/integrations")).json()
  ).imports.find((kind: { kind: string }) => kind.kind === "leads");
  expect(columns.join(",")).toBe(HEADER);
  await choose(example);
  await expect(preview.getByRole("button", { name: "Import 1 row" })).toBeEnabled();
  // Left unsaved, so that the demo company's figures stay as they are.
  await preview.getByRole("button", { name: "Discard" }).click();
  await expect(preview).toHaveCount(0);
});

test("a visitor can look but not connect or import", async ({ page }) => {
  await openDemo(page);
  await page.goto("/integrations");
  await expect(page.getByText("Only administrators can connect services.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Connect" })).toHaveCount(0);
  await expect(page.locator("input[type=file]")).toHaveCount(0);
});
