import { expect, type Page, test } from "@playwright/test";

import { openAsOwner, openDemo } from "./helpers";

async function runAgents(page: Page, objective: string) {
  await page.getByLabel("Objective").fill(objective);
  await page.getByRole("button", { name: "Run agents" }).click();
  await expect(page).toHaveURL(/run=\d+/);
  await expect(page.getByTestId("report")).toContainText(objective);
  await expect(page.getByTestId("report")).toContainText("not written by AI");
}

test("a visitor runs the agents and replays the recorded events", async ({ page }) => {
  await openDemo(page);
  await page.getByRole("link", { name: "AI Workforce" }).click();
  await expect(page.getByTestId("mode")).toContainText("No AI in use");
  await expect(page.getByRole("button", { name: "Stop all automation" })).toHaveCount(0);

  await runAgents(page, "Which campaigns waste ad spend?");
  await expect(page.getByTestId("report")).toContainText("Paid Social");
  const events = page.getByTestId("events");
  await expect(events).toContainText("Executive → Marketing");
  await expect(events).toContainText("get_breakdown");
  await expect(events).toContainText("Governance");

  // Back to the first event: the network must show only what had happened by then.
  const network = page.getByTestId("network");
  await expect(network).not.toContainText("Working");
  await page.getByLabel("Step through").fill("1");
  await expect(events.getByRole("listitem")).toHaveCount(1);
  await expect(network).toContainText("Working");
  await expect(network).not.toContainText("Finished");

  await page.getByTestId("agents").getByRole("button", { name: "Marketing" }).click();
  const sheet = page.getByRole("dialog");
  await expect(sheet).toContainText("get_breakdown");
  await expect(sheet).toContainText("Only administrators can change these.");
  await page.keyboard.press("Escape");

  // A visitor's run can look things up but never asks for an action.
  await page.getByRole("link", { name: "Approval Center" }).click();
  await expect(page.getByText("Nothing is waiting for approval.")).toBeVisible();

  await page.getByRole("link", { name: "Command Center" }).click();
  const status = page.getByTestId("agent-status");
  await expect(status).toContainText("9 of 9 agents ready");
  await expect(status).toContainText("0 actions waiting");
});

test("an owner's run asks for approval and a rejected action is recorded", async ({ page }) => {
  await openAsOwner(page);
  await page.getByRole("link", { name: "AI Workforce" }).click();
  await expect(page.getByRole("button", { name: "Stop all automation" })).toBeVisible();
  await runAgents(page, "Give me an overview of the business");

  await page.getByRole("link", { name: "Approval Center" }).click();
  const request = page.getByTestId("request").first();
  await expect(request).toContainText("Approving adds this to the decision log");
  const title = await request.getByRole("heading").innerText();
  const note = `Browser test ${Date.now()}`;
  await request.getByRole("textbox").fill(note);
  await request.getByRole("button", { name: "Reject" }).click();
  await expect(page.getByRole("heading", { name: title, exact: true })).toHaveCount(0);
  await page.getByRole("radio", { name: "Decided" }).click();
  await expect(page.getByTestId("request").filter({ hasText: note })).toContainText("Rejected by");
});

test("market research says when no saved source answers", async ({ page }) => {
  await openDemo(page);
  await page.getByRole("link", { name: "Market Research" }).click();
  await expect(page.getByText("Public pages saved from")).toBeVisible();
  await expect(page.getByLabel("Address of a public page")).toHaveCount(0);
  await page.getByLabel("Research question").fill("How do I bake sourdough bread?");
  await page.getByRole("button", { name: "Research", exact: true }).click();
  await expect(page.getByTestId("report")).toContainText("None of the saved web sources match");
});

test("the workforce page fits a phone @mobile", async ({ page }) => {
  await openDemo(page);
  await page.goto("/workforce");
  await expect(page.getByTestId("agents")).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});
