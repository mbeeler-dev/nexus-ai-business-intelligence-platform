import { expect, type Page, test } from "@playwright/test";

async function openDemo(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Explore the demo" }).click();
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
  await expect(page.getByTestId("metric-net_revenue")).toHaveText(/\$/);
}

test("a signed-out visitor is sent to the login page", async ({ page }) => {
  await page.goto("/settings");
  await expect(page).toHaveURL("/login");
});

test("a wrong password shows an error", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill("owner@apex.example");
  await page.getByLabel("Password").fill("wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Email or password is incorrect.")).toBeVisible();
});

test("the dashboard shows what the API computed, without console errors", async ({ page }) => {
  await openDemo(page);
  const errors: string[] = [];
  page.on("console", (message) => message.type() === "error" && errors.push(message.text()));
  page.on("pageerror", (error) => errors.push(error.message));
  await page.reload();

  const response = await page.request.get(
    "/api/v1/dashboard/summary?start=2026-09-02&end=2026-11-30",
  );
  const { metrics } = await response.json();
  const thousands = (metrics[0].value / 1000).toFixed(1).replace(/\.0$/, "");
  await expect(page.getByTestId("metric-net_revenue")).toHaveText(`$${thousands}K`);
  await expect(page.getByText("Synthetic data")).toBeVisible();
  await expect(page.locator(".recharts-surface").first()).toBeVisible();
  await expect(page.getByText("Paid Social costs more than it earns")).toBeVisible();
  expect(errors).toEqual([]);
});

test("a metric can be traced to its formula and inputs", async ({ page }) => {
  await openDemo(page);
  await page.getByTestId("metric-operating_profit").click();
  const inspector = page.getByRole("dialog");
  await expect(inspector.getByText(/Net revenue − cost of goods/)).toBeVisible();
  await expect(inspector.getByText("Operating expenses", { exact: true })).toBeVisible();
  await expect(inspector.getByText(/order_items/)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(inspector).toBeHidden();
});

test("date filters recompute the figures and survive a reload", async ({ page }) => {
  await openDemo(page);
  const revenue = page.getByTestId("metric-net_revenue");
  const before = (await revenue.textContent()) ?? "";
  await page.getByRole("radio", { name: "12 months" }).click();
  await expect(page.getByTestId("period")).toContainText("Dec 1, 2025 – Nov 30, 2026");
  await expect(revenue).not.toHaveText(before);
  const after = (await revenue.textContent()) ?? "";
  await page.reload();
  await expect(revenue).toHaveText(after);

  await page.getByRole("radio", { name: "Custom" }).click();
  await page.getByLabel("Start date").fill("2026-03-01");
  await page.getByLabel("End date").fill("2026-03-31");
  await expect(page.getByTestId("period")).toContainText("Mar 1, 2026 – Mar 31, 2026");
});

test("the question bar answers from data and declines what it cannot do", async ({ page }) => {
  await openDemo(page);
  await page.keyboard.press("ControlOrMeta+k");
  await page.keyboard.type("Which channels are losing money?");
  await page.keyboard.press("Enter");
  const answer = page.getByTestId("answer");
  await expect(answer).toContainText("Paid Social");
  await expect(answer).toContainText("not written by AI");
  await page.getByLabel("Ask a question about your metrics").fill("Why did profit fall?");
  await page.keyboard.press("Enter");
  await expect(answer).toContainText("I can't answer that one yet");
});

test("charts can be read as tables", async ({ page }) => {
  await openDemo(page);
  await page.getByRole("button", { name: "Show Revenue forecast as a table" }).click();
  await expect(page.getByRole("columnheader", { name: "Week ending" })).toBeVisible();
});

test("the demo is read-only and unbuilt modules say so", async ({ page }) => {
  await openDemo(page);
  await expect(page.getByRole("heading", { name: "Recent decisions" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Log", exact: true })).toHaveCount(0);
  await page.getByRole("link", { name: /Workflow Studio/ }).click();
  await expect(page.getByText("This module is not built yet.")).toBeVisible();
});

test("the theme switch changes and keeps the theme", async ({ page }) => {
  await openDemo(page);
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.getByRole("button", { name: /Switch between dark and light/ }).click();
  await expect(page.locator("html")).toHaveClass(/light/);
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/light/);
});

test("the layout fits a phone and the menu works @mobile", async ({ page }) => {
  await openDemo(page);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBe(0);
  await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Settings", level: 1 })).toBeVisible();
  await expect(page.getByRole("dialog")).toBeHidden();
});
