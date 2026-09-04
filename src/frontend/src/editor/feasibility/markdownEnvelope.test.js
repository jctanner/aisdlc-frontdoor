import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
import { JSDOM } from "jsdom";
import { joinFrontmatter, normalizeMarkdown, splitFrontmatter } from "./markdownEnvelope.js";
import { addStableBlockIds, stripGeneratedBlockIds } from "./blockIdentity.js";
import { diagnoseMarkdown } from "./markdownDiagnostics.js";

const fixturePath = fileURLToPath(new URL("./fixture.md", import.meta.url));
const dom = new JSDOM("<!doctype html><html><body></body></html>");
globalThis.window = dom.window;
globalThis.document = dom.window.document;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
const { Editor } = await import("@tiptap/core");
const { Markdown } = await import("@tiptap/markdown");
const StarterKit = (await import("@tiptap/starter-kit")).default;
const { Table } = await import("@tiptap/extension-table");
const TableCell = (await import("@tiptap/extension-table-cell")).default;
const TableHeader = (await import("@tiptap/extension-table-header")).default;
const TableRow = (await import("@tiptap/extension-table-row")).default;
const TaskItem = (await import("@tiptap/extension-task-item")).default;
const TaskList = (await import("@tiptap/extension-task-list")).default;

function withoutGeneratedIds(json) {
  if (!json || typeof json !== "object") return json;
  if (Array.isArray(json)) return json.map(withoutGeneratedIds);
  return Object.fromEntries(Object.entries(json).filter(([key]) => key !== "blockId").map(([key, value]) => [key, withoutGeneratedIds(value)]));
}

function editorFor(content) {
  return new Editor({ extensions: [StarterKit, Table, TableRow, TableHeader, TableCell, TaskList, TaskItem, Markdown], content, contentType: "markdown" });
}

test("preserves frontmatter as an opaque envelope", async () => {
  const fixture = await readFile(fixturePath, "utf8");
  const { frontmatter, content } = splitFrontmatter(fixture);
  assert.equal(frontmatter, "---\nstrat_id: RHAISTRAT-2\ntitle: LLM Wiki Service\nsource_rfe: RHAIRFE-2\njira_key: RHAISTRAT-2\npriority: Critical\nstatus: Refined\nworkflow: local\nlatest_diff: null\n---\n");
  assert.equal(content.includes("## Business Need (from RFE)"), true);
  assert.equal(joinFrontmatter(frontmatter, content), fixture);
});

test("supported Markdown round-trips semantically", async () => {
  const frontmatter = "---\nstrat_id: RHAISTRAT-2\n---\n";
  const content = "## Summary\n\nA supported request.\n\n- **Clear scope**\n- [ ] Review strategy\n\n```yaml\nkind: rfe\n```\n";
  const first = editorFor(content);
  const serialized = first.getMarkdown();
  const second = editorFor(serialized);
  assert.deepEqual(withoutGeneratedIds(second.getJSON()), withoutGeneratedIds(first.getJSON()));
  assert.equal(normalizeMarkdown(joinFrontmatter(frontmatter, serialized)).startsWith("---\nstrat_id: RHAISTRAT-2"), true);
  first.destroy();
  second.destroy();
});

test("assigns stable block IDs without exporting them to Markdown", async () => {
  const fixture = await readFile(fixturePath, "utf8");
  const { content } = splitFrontmatter(fixture);
  const editor = editorFor(content);
  const withIds = addStableBlockIds(editor.getJSON());
  assert.ok(withIds.content.some((node) => node.attrs?.blockId));
  assert.doesNotMatch(editor.getMarkdown(), /blockId|block-\d+/);
  assert.deepEqual(stripGeneratedBlockIds(withIds), stripGeneratedBlockIds(editor.getJSON()));
  editor.destroy();
});

test("reports unsupported Markdown instead of silently accepting it", () => {
  const diagnostics = diagnoseMarkdown("![diagram](image.png)\n\n[^note] footnote\n\n<div>raw</div>");
  assert.deepEqual(diagnostics.map(({ code }) => code), ["raw-html", "image", "footnote"]);
});
