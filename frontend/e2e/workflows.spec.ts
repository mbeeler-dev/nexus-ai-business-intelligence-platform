import { expect, test } from "@playwright/test";

import { openAsOwner, openDemo } from "./helpers";

test("a workflow is built by hand, saved and run", async ({ page }) => {
  await openAsOwner(page);
  await page.goto("/workflows");
  await page.getByRole("button", { name: "New workflow" }).click();
  await page.getByRole("button", { name: "Empty workflow" }).click();
  const problems = page.getByTestId("problems");
  const inspector = page.getByTestId("inspector");
  await expect(problems.getByRole("listitem").first()).toBeVisible();

  await page.getByLabel("Name", { exact: true }).fill("Big open leads");
  // One step by click, which also connects it, and one dragged onto the canvas.
  await page.getByRole("button", { name: "Read data" }).click();
  await inspector.getByLabel("Source").selectOption({ label: "Open leads, scored" });
  await page
    .getByRole("button", { name: "Notify", exact: true })
    .dragTo(page.getByRole("group", { name: /Workflow canvas/ }), {
      targetPosition: { x: 540, y: 380 },
    });
  await expect(page.locator(".react-flow__node")).toHaveCount(3);
  await inspector.getByLabel("Title or subject").fill("{{count}} leads");
  await inspector.getByLabel("Message").fill("{{list}}");
  await expect(problems).toContainText("Notify");

  await page.locator(".react-flow__node").filter({ hasText: "Read data" }).click();
  await inspector.getByLabel("Then").selectOption({ label: "Notify" });
  await expect(page.locator(".react-flow__edge")).toHaveCount(2);
  await expect(problems).toContainText("Complete. Save it to run it.");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(problems).toContainText("Complete and ready to run.");

  await page.getByRole("button", { name: "Run now" }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Done");
  await page.getByRole("button", { name: "Notifications" }).click();
  await expect(page.getByRole("dialog").getByText("50 leads").first()).toBeVisible();
  await page.keyboard.press("Escape");

  await page.reload();
  await page.getByRole("radio", { name: "Build" }).click();
  await expect(page.getByRole("heading", { name: "Big open leads" })).toBeVisible();
  await expect(page.locator(".react-flow__edge")).toHaveCount(2);
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page.getByRole("button", { name: "Click again to delete" }).click();
  await expect(page.getByRole("heading", { name: "Workflow Studio" })).toBeVisible();
  await expect(page.getByText("Big open leads")).toHaveCount(0);
});

test("emails wait for a person, and rejecting sends nothing", async ({ page }) => {
  await openAsOwner(page);
  await page.goto("/workflows");
  await page.getByRole("link", { name: "New lead outreach" }).first().click();
  await page.getByRole("button", { name: "Run now" }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Waiting for approval");
  const title = (await page.getByRole("heading", { name: /^Run \d+$/ }).textContent()) ?? "";

  await page.getByRole("link", { name: "Open the Approval Center" }).click();
  const request = page
    .getByTestId("request")
    .filter({ has: page.getByRole("link", { name: title, exact: true }) });
  await expect(request).toContainText("Send an email");
  await expect(request).toContainText("the service is not connected");
  await expect(request).toContainText("Parts supply for");
  await request.getByRole("button", { name: "Reject" }).click();
  await expect(request).toHaveCount(0);

  await page.goto("/workflows");
  await page.getByRole("link", { name: "New lead outreach" }).first().click();
  await page.getByRole("radio", { name: "Runs" }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Done");
  await expect(page.getByRole("button", { name: /Send the emails.*Not needed/ })).toBeVisible();
});

test("a visitor can run a workflow but not change it", async ({ page }) => {
  await openDemo(page);
  await page.goto("/workflows");
  await expect(page.getByRole("button", { name: "New workflow" })).toHaveCount(0);
  await page.getByRole("link", { name: "Customer feedback sorting" }).click();
  await expect(page.getByLabel("Name", { exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Save" })).toHaveCount(0);
  await page.getByRole("button", { name: "Run now" }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Done");
  await expect(page.getByText("No AI model was used.")).toBeVisible();
});

test("the Command Center counts workflows and labels saved time as an estimate", async ({
  page,
}) => {
  await openDemo(page);
  const card = page.getByTestId("automation-status");
  await expect(card).toContainText(/\d+ of \d+ workflows on/);
  await expect(card).toContainText(/not estimated|your team's own estimates/);
});

test("workflows and integrations fit a phone @mobile", async ({ page }) => {
  await openDemo(page);
  for (const path of ["/workflows", "/integrations"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
    ).toBeLessThanOrEqual(0);
  }
  await page.goto("/workflows");
  await page.getByRole("link", { name: "Customer churn investigation" }).click();
  await expect(page.locator(".react-flow__node").first()).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
  ).toBeLessThanOrEqual(0);
});
