import { readFileSync } from "node:fs";

import { expect, type Page } from "@playwright/test";

export async function openDemo(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Explore the demo" }).click();
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
  await expect(page.getByTestId("metric-net_revenue")).toHaveText(/\$/);
}

/** Signs in with the owner account that setup.sh wrote to .env. */
export async function openAsOwner(page: Page) {
  const env = readFileSync("../.env", "utf8");
  const read = (name: string) => env.match(new RegExp(`^${name}=(.*)$`, "m"))?.[1];
  await page.goto("/login");
  await page.getByLabel("Email").fill(read("NEXUS_ADMIN_EMAIL") ?? "owner@apex.example");
  await page.getByLabel("Password").fill(read("NEXUS_ADMIN_PASSWORD") ?? "");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Command Center" })).toBeVisible();
}
