import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { joinFrontmatter, splitFrontmatter } from "./markdownEnvelope.js";

const fixturePath = new URL("./fixture.md", import.meta.url);

test("preserves frontmatter as an opaque envelope", async () => {
  const fixture = await readFile(fixturePath, "utf8");
  const { frontmatter, content } = splitFrontmatter(fixture);
  assert.equal(frontmatter, "---\nstrat_id: RHAISTRAT-2\ntitle: LLM Wiki Service\nsource_rfe: RHAIRFE-2\njira_key: RHAISTRAT-2\npriority: Critical\nstatus: Refined\nworkflow: local\nlatest_diff: null\n---\n");
  assert.equal(content.includes("## Business Need (from RFE)"), true);
  assert.equal(joinFrontmatter(frontmatter, content), fixture);
});

test("passes Markdown without frontmatter through unchanged", () => {
  assert.deepEqual(splitFrontmatter("# Title\n"), { frontmatter: "", content: "# Title\n" });
  assert.equal(joinFrontmatter("", "# Title\n"), "# Title\n");
});
