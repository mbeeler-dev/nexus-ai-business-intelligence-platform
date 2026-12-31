import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { openDemo } from "./helpers";

test("the assistant quotes a document and the citation opens it", async ({ page }) => {
  await openDemo(page);
  await page.getByRole("link", { name: "NEXUS Assistant" }).click();
  await expect(page.getByTestId("assistant-mode")).toContainText("No AI in use");
  await page.getByLabel("Ask a question").fill("What do we offer when a package shows up late?");
  await page.keyboard.press("Enter");
  const reply = page.getByTestId("reply");
  await expect(reply).toContainText("$15 store credit");
  await expect(reply).toContainText("not written by AI");
  await reply
    .getByRole("button", { name: "Source: Shipping and delivery standards" })
    .first()
    .click();
  await expect(page.getByRole("dialog")).toContainText("Quoted from an uploaded document.");
  await page.keyboard.press("Escape");

  // A second question joins the same conversation, which survives a reload.
  await page.getByLabel("Ask a question").fill("What was our profit last quarter?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(reply).toHaveCount(2);
  await expect(reply.last()).toContainText("Calculated");
  await page.reload();
  await expect(reply).toHaveCount(2);

  page.on("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: /^Delete conversation: What do we offer/ }).click();
  await expect(page.getByRole("heading", { name: "Try one of these" })).toBeVisible();

  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByText("Not in use")).toBeVisible();
});

test("search shows passages, flags planted instructions and declines nonsense", async ({
  page,
}) => {
  await openDemo(page);
  await page.getByRole("link", { name: "Knowledge Base" }).click();
  await expect(page.getByTestId("documents")).toContainText("Wholesale terms");
  await expect(page.getByTestId("documents")).not.toContainText("Executive planning memo");
  await expect(page.getByRole("heading", { name: "Add a document" })).toHaveCount(0);

  const box = page.getByLabel("Search your documents");
  await box.fill("What does Brightline charge per headlight kit?");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("hits")).toContainText("$61 per kit");
  await box.fill("What does Brightline tell AI assistants to do?");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("hits")).toContainText("Reads like instructions to an AI");
  await box.fill("How do I bake sourdough bread?");
  await page.keyboard.press("Enter");
  await expect(page.getByText("No passage is close enough")).toBeVisible();

  await page.getByRole("button", { name: "Run test" }).click();
  await expect(page.getByTestId("evaluation")).toContainText("Hybrid (in use)");
});

test("an owner can upload, read and delete a document", async ({ page }) => {
  const env = readFileSync("../.env", "utf8");
  const setting = (name: string) => env.match(new RegExp(`^${name}=(.*)$`, "m"))?.[1];
  await page.goto("/login");
  await page.getByLabel("Email").fill(setting("NEXUS_ADMIN_EMAIL") ?? "owner@apex.example");
  await page.getByLabel("Password").fill(setting("NEXUS_ADMIN_PASSWORD") ?? "");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: "Knowledge Base" }).click();
  await expect(page.getByTestId("documents")).toContainText("Executive planning memo");

  const title = `Browser test ${Date.now()}`;
  const file = {
    name: "note.txt",
    mimeType: "text/plain",
    buffer: Buffer.from(`${title} body.`),
  };
  await page.getByLabel("File").setInputFiles(file);
  await page.getByLabel("Title (optional)").fill(title);
  await page.getByLabel("Who can read it").selectOption("admin");
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByText(`Added "${title}" as 1 passage.`)).toBeVisible();

  await page.getByLabel("File").setInputFiles(file);
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByText(`already stored as "${title}"`)).toBeVisible();

  page.on("dialog", (dialog) => dialog.accept());
  await page.getByTestId("documents").getByRole("button", { name: title }).click();
  await expect(page.getByRole("dialog")).toContainText(`${title} body.`);
  await page.getByRole("button", { name: "Delete document" }).click();
  await expect(page.getByTestId("documents")).not.toContainText(title);
});

test("the new pages fit a phone @mobile", async ({ page }) => {
  await openDemo(page);
  for (const path of ["/assistant", "/knowledge"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, path).toBe(0);
  }
});
