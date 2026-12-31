import { expect, test } from "@playwright/test";

import { openAsOwner, openDemo } from "./helpers";

test("marketing shows campaign results and the next-dollar estimate", async ({ page }) => {
  await openDemo(page);
  await page.getByRole("link", { name: "Marketing Intelligence" }).click();
  const social = page
    .getByRole("group", { name: "Return on the next ad dollar by channel" })
    .getByRole("row", { name: /Paid Social/ });
  await expect(social).toContainText("Past its useful level");
  await expect(page.getByRole("group", { name: "Campaigns" })).toContainText("Fall Tune-Up 2026");

  // While a campaign runs, its pace is projected to the end.
  await page.getByLabel("As of").fill("2026-10-15");
  await expect(page).toHaveURL(/end=2026-10-15/);
  await expect(page.getByRole("group", { name: "Campaigns" })).toContainText("by the end");
});

test("sales ranks leads and customers, and shows how the models were tested", async ({ page }) => {
  await openDemo(page);
  await page.goto("/sales");
  const leads = page.getByRole("group", { name: "Open leads" });
  await expect(leads.locator("tbody tr")).toHaveCount(
    Number(await page.getByTestId("open-leads").innerText()),
  );
  const tests = page.getByRole("group", { name: "Model test results" });
  await expect(tests).toContainText("Simple rule");
  // Demo visitors can look but not train.
  await expect(page.getByRole("button", { name: "Retrain" })).toHaveCount(0);

  await page.getByRole("radio", { name: "Customers" }).click();
  await expect(page).toHaveURL(/view=customers/);
  await expect(page.getByRole("group", { name: "Customers at risk" })).toContainText(
    "Slowest delivery",
  );
  await expect(page.getByRole("group", { name: "Customer groups" })).toContainText("buyers");
});

test("the owner retrains a model and gets a new version", async ({ page }) => {
  await openAsOwner(page);
  await page.goto("/sales");
  const summary = page.getByText(/^Versions \(\d+\)$/);
  const before = Number((await summary.innerText()).match(/\d+/)?.[0]);
  await page.getByRole("button", { name: "Retrain" }).click();
  await expect(summary).toHaveText(`Versions (${before + 1})`, { timeout: 20_000 });
  await summary.click();
  await expect(page.getByTestId("versions-leads").getByRole("listitem").first()).toContainText(
    `Version ${before + 1}, in use`,
  );
});

test("finance shows the statement and explains its detector", async ({ page }) => {
  await openDemo(page);
  await page.goto("/finance");
  const statement = page.getByRole("group", { name: "Profit and loss by month" });
  await expect(statement.getByRole("row", { name: /Operating profit/ })).toContainText("−17,181");
  await expect(page.getByRole("group", { name: "Unusual costs and weeks" })).toContainText(
    "Shipping",
  );
  await page.getByText("How well does it catch problems?").click();
  await expect(page.getByRole("group", { name: "Detector test results" })).toBeVisible();
});

test("a scenario changes the projection and never the recorded year", async ({ page }) => {
  await openDemo(page);
  await page.goto("/simulation");
  const profit = page.getByTestId("projected-profit");
  await expect(profit).toHaveText("$116.5K");
  const row = page
    .getByRole("group", { name: "Recorded year and scenario" })
    .getByRole("row", { name: /Operating profit/ });
  await expect(row).toContainText("$116,482");

  await page.getByRole("slider", { name: "Staffing expenses" }).fill("0.2");
  // 20% of $486,500 of payroll comes straight off the profit.
  await expect(row).toContainText("$19,182");
  await expect(row).toContainText("$116,482");
  await expect(profit).toHaveText("$19.2K");

  await page.getByRole("button", { name: "Reset" }).click();
  await expect(profit).toHaveText("$116.5K");
});

test("the new pages fit a phone @mobile", async ({ page }) => {
  await openDemo(page);
  for (const path of ["/marketing", "/sales", "/sales?view=customers", "/finance", "/simulation"]) {
    await page.goto(path);
    await expect(page.locator("main table").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width, path).toBeLessThanOrEqual(page.viewportSize()!.width);
  }
});
