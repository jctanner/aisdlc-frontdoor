// Browser tests for /test-editor and the SME input full editor.
//
// They run against a running front door; nothing is saved to the backend:
// every SME editor test fails if the page sends a POST.
//
//   FRONTDOOR_E2E_URL=http://127.0.0.1:8127 npm run test:e2e
//
// Optional environment:
//   FRONTDOOR_E2E_SME_FEATURE     feature whose SME input is open (adds a note)
//   FRONTDOOR_E2E_CLOSED_FEATURE  feature whose SME input is closed
//   FRONTDOOR_E2E_CHROME          browser executable (default: Playwright's)
//   FRONTDOOR_E2E_RESOLVE         "host=ip" to resolve the URL's host without DNS
import assert from "node:assert/strict";
import { after, before, describe, test } from "node:test";
import { chromium } from "playwright";

const BASE = (process.env.FRONTDOOR_E2E_URL || "").replace(/\/$/, "");
const SME_FEATURE = process.env.FRONTDOOR_E2E_SME_FEATURE || "";
const CLOSED_FEATURE = process.env.FRONTDOOR_E2E_CLOSED_FEATURE || "";

let browser;

before(async () => {
  assert.ok(BASE, "Set FRONTDOOR_E2E_URL to the front door's base URL");
  const args = [];
  if (process.env.FRONTDOOR_E2E_RESOLVE) {
    const [host, ip] = process.env.FRONTDOOR_E2E_RESOLVE.split("=");
    args.push(`--host-resolver-rules=MAP ${host} ${ip}`);
  }
  browser = await chromium.launch({ executablePath: process.env.FRONTDOOR_E2E_CHROME || undefined, args });
});

after(async () => { await browser?.close(); });

async function openPage(path) {
  const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
  const errors = [];
  const posts = [];
  const apiRequests = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  page.on("request", (request) => {
    if (request.method() === "POST") posts.push(request.url());
    if (new URL(request.url()).pathname.startsWith("/api/")) apiRequests.push(request.url());
  });
  await page.goto(`${BASE}${path}`);
  return { page, errors, posts, apiRequests };
}

const lineTexts = (pane) => pane.locator(".cm-line").evaluateAll((lines) => lines.map((line) => line.textContent));

describe("/test-editor", () => {
  let page; let errors; let apiRequests;
  before(async () => {
    ({ page, errors, apiRequests } = await openPage("/test-editor"));
    await page.evaluate(() => window.localStorage.clear());
    await page.reload();
    await page.waitForSelector(".cm-editor");
  });
  after(async () => { await page.evaluate(() => window.localStorage.clear()); await page.close(); });

  test("loads the fixture without feature or Jira requests", async () => {
    assert.ok(await page.locator(".test-editor-toc-item").count() > 10);
    assert.equal(await page.locator(".test-editor-controls .pf-v6-c-label").innerText(), "Fixture (not saved)");
    assert.deepEqual(apiRequests, []);
  });

  test("rejects edits outside the SME section", async () => {
    await page.locator(".test-editor-toc-item").first().click();
    await page.keyboard.type("ZZZ-OUTSIDE");
    assert.equal(await page.locator(".cm-content").evaluate((el) => el.textContent.includes("ZZZ-OUTSIDE")), false);
  });

  test("keeps a comment on its text when lines are added above it", async () => {
    const sme = page.locator(".test-editor-toc-item", { hasText: "Staff Engineer / SME Input" });
    await sme.click();
    await page.keyboard.press("ArrowDown"); await page.keyboard.press("ArrowDown"); await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Home"); await page.keyboard.press("Shift+End");
    await page.getByRole("button", { name: "Add comment" }).click();
    await page.locator(".test-editor-comment-form textarea").fill("anchor probe");
    await page.locator(".test-editor-comment-form").getByRole("button", { name: "Save" }).click();
    const before = await page.locator(".test-editor-comment-meta strong").innerText();
    const [, startBefore] = before.match(/Lines (\d+)/);
    await sme.click();
    await page.keyboard.press("ArrowDown"); await page.keyboard.press("Home");
    await page.keyboard.type("a\nb\nc\n");
    const afterText = await page.locator(".test-editor-comment-meta strong").innerText();
    const [, startAfter] = afterText.match(/Lines (\d+)/);
    assert.equal(Number(startAfter), Number(startBefore) + 3);
    assert.equal(await page.locator(".test-editor-controls .pf-v6-c-label").innerText(), "Unsaved changes");
  });

  test("lets the comment text box keep focus", async () => {
    await page.locator(".test-editor-comment").getByRole("button", { name: "Edit" }).click();
    await page.locator(".test-editor-comment-form textarea").click();
    assert.equal(await page.evaluate(() => document.activeElement?.getAttribute("aria-label")), "Comment text");
    await page.locator(".test-editor-comment-form").getByRole("button", { name: "Cancel" }).click();
  });

  test("discards a new comment cancelled before it has text", async () => {
    const count = await page.locator(".test-editor-comment").count();
    await page.locator(".test-editor-toc-item").first().click();
    await page.keyboard.press("Shift+End");
    await page.getByRole("button", { name: "Add comment" }).click();
    assert.equal(await page.locator(".test-editor-comment").count(), count + 1);
    await page.locator(".test-editor-comment-form").getByRole("button", { name: "Cancel" }).click();
    assert.equal(await page.locator(".test-editor-comment").count(), count);
  });

  test("saves comments with the document, not before", async () => {
    await page.reload(); await page.waitForSelector(".cm-editor");
    assert.equal(await page.locator(".test-editor-comment").count(), 0);
    assert.deepEqual(errors, []);
  });
});

async function smeStage(page, featureId) {
  const feature = await page.evaluate((id) => fetch(`/api/features/${encodeURIComponent(id)}`).then((response) => response.json()), featureId);
  const stage = feature.workflow.findIndex((step) => step.label === "SME input (human/local)");
  assert.ok(stage >= 0, `${featureId} has no SME input step`);
  return stage;
}

describe("SME input full editor", () => {
  test("switches between the form and the full editor", { skip: !(SME_FEATURE || CLOSED_FEATURE) && "set FRONTDOOR_E2E_SME_FEATURE or FRONTDOOR_E2E_CLOSED_FEATURE" }, async () => {
    const featureId = SME_FEATURE || CLOSED_FEATURE;
    const { page, errors, posts } = await openPage("/features");
    const stage = await smeStage(page, featureId);
    await page.goto(`${BASE}/features/${featureId}?mode=strat&stage=${stage}`);
    await page.click("#sme-view-editor");
    await page.waitForSelector(".sme-editor .cm-editor");
    assert.match(page.url(), /view=editor/);
    assert.equal(await page.locator(".feature-workspace-grid > aside").count(), 0);
    assert.equal(await page.locator(".workspace-inspector").count(), 0);
    const strategy = page.locator(".sme-editor-pane").nth(0);
    // The SME section is the last one; scroll to the end to render it if present.
    await strategy.locator(".cm-scroller").evaluate((el) => { el.scrollTop = el.scrollHeight; });
    await page.waitForTimeout(200);
    assert.equal((await lineTexts(strategy)).some((text) => /^##\s+Staff Engineer \/ SME Input/.test(text)), false);
    await strategy.locator(".cm-content").click();
    await page.keyboard.type("ZZZ-READONLY");
    assert.equal(await strategy.evaluate((el) => el.textContent.includes("ZZZ-READONLY")), false);
    await page.reload(); await page.waitForSelector(".sme-editor .cm-editor");
    await page.click("#sme-view-form");
    assert.doesNotMatch(page.url(), /view=editor/);
    assert.ok(await page.locator(".workspace-inspector").count() > 0);
    assert.deepEqual(posts, []);
    assert.deepEqual(errors, []);
    await page.close();
  });

  test("adds a review note to the SME input without saving it", { skip: !SME_FEATURE && "set FRONTDOOR_E2E_SME_FEATURE" }, async () => {
    const { page, errors, posts } = await openPage("/features");
    const stage = await smeStage(page, SME_FEATURE);
    await page.goto(`${BASE}/features/${SME_FEATURE}?mode=strat&stage=${stage}&view=editor`);
    await page.waitForSelector(".sme-editor .cm-editor");
    const strategy = page.locator(".sme-editor-pane").nth(0);
    const sme = page.locator(".sme-editor-pane").nth(1);
    const line = strategy.locator(".cm-line").filter({ hasText: /\w{4,}.*\w{4,}/ }).nth(2);
    const box = await line.boundingBox();
    await page.mouse.move(box.x + 30, box.y + 4);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width - 10, box.y + 4, { steps: 6 });
    await page.mouse.up();
    await strategy.getByRole("button", { name: /Add review note/ }).click();
    await page.keyboard.type("e2e review note");
    await page.keyboard.press("Control+Enter");
    const smeLines = await lineTexts(sme);
    assert.ok(smeLines.some((text) => text.startsWith("**Review note — ")));
    assert.ok(smeLines.includes("e2e review note"));
    assert.equal(await strategy.locator(".cm-comment-highlight").count() > 0, true);
    assert.equal(await page.locator(".sme-editor-actions .pf-v6-c-label").innerText(), "Unsaved changes");
    await page.click("#sme-view-form");
    assert.ok(await page.locator("textarea").first().evaluate((el) => el.value.includes("e2e review note")));
    assert.deepEqual(posts, []);
    assert.deepEqual(errors, []);
    await page.close();
  });

  test("is read-only once SME input is closed", { skip: !CLOSED_FEATURE && "set FRONTDOOR_E2E_CLOSED_FEATURE" }, async () => {
    const { page, errors, posts } = await openPage("/features");
    const stage = await smeStage(page, CLOSED_FEATURE);
    await page.goto(`${BASE}/features/${CLOSED_FEATURE}?mode=strat&stage=${stage}&view=editor`);
    await page.waitForSelector(".sme-editor .cm-editor");
    assert.match(await page.locator(".sme-editor-closed").innerText(), /SME input is closed/);
    assert.equal(await page.getByRole("button", { name: "Save SME input" }).count(), 0);
    const sme = page.locator(".sme-editor-pane").nth(1);
    await sme.locator(".cm-content").click();
    await page.keyboard.type("ZZZ-CLOSED");
    assert.equal(await sme.evaluate((el) => el.textContent.includes("ZZZ-CLOSED")), false);
    await page.click("#sme-view-form");
    assert.equal(await page.getByRole("button", { name: "Save SME input" }).count(), 0);
    assert.deepEqual(posts, []);
    assert.deepEqual(errors, []);
    await page.close();
  });
});
