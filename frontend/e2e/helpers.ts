import { expect, type Page } from "@playwright/test";

export async function openDemo(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Explore the demo" }).click();
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
  await expect(page.getByTestId("metric-net_revenue")).toHaveText(/\$/);
}
