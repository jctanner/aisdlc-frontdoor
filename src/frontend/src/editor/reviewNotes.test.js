import assert from "node:assert/strict";
import { test } from "node:test";
import { appendReviewNote, formatReviewNote, locateQuote, MAX_QUOTE_CHARS, parseReviewNotes, sectionForLine } from "./reviewNotes.js";

const strategy = "## Summary\n\nThe initial release should use the\nrhoai-mcp plugin only.\n\n### Risks\n\n- Storage   growth is unbounded.\n";

test("formats a note as a quoted block under a section label", () => {
  const note = formatReviewNote({ section: "1 Summary", quote: "line one\n\nline two", body: "Defer this." });
  assert.equal(note, "**Review note — 1 Summary**\n> line one\n>\n> line two\n\nDefer this.");
});

test("demotes level-1 and level-2 headings in the note body", () => {
  const note = formatReviewNote({ section: "S", quote: "q", body: "## Not a section\n# Nor this\n### Fine" });
  assert.match(note, /^### Not a section$/m);
  assert.match(note, /^### Nor this$/m);
  assert.doesNotMatch(note, /^#{1,2} /m);
});

test("appends notes after existing input with one blank line", () => {
  assert.equal(appendReviewNote("Existing guidance.\n\n", "NOTE"), "Existing guidance.\n\nNOTE\n");
  assert.equal(appendReviewNote("", "NOTE"), "NOTE\n");
});

test("parses notes back out of the SME input with their offsets", () => {
  const first = formatReviewNote({ section: "1 Summary", quote: "The initial release should use the\nrhoai-mcp plugin only.", body: "Agreed." });
  const second = formatReviewNote({ section: "1.1 Risks", quote: "Storage growth is unbounded.", body: "Add a quota." });
  const draft = appendReviewNote(appendReviewNote("Scope: split.", first), second);
  const notes = parseReviewNotes(draft);
  assert.deepEqual(notes.map((note) => note.section), ["1 Summary", "1.1 Risks"]);
  assert.equal(notes[0].quote, "The initial release should use the\nrhoai-mcp plugin only.");
  assert.equal(draft.slice(notes[1].from).startsWith("**Review note — 1.1 Risks**"), true);
});

test("locates a quote in the strategy despite whitespace changes", () => {
  const range = locateQuote(strategy, "The initial release should use the rhoai-mcp plugin only.");
  assert.equal(strategy.slice(range.from, range.to), "The initial release should use the\nrhoai-mcp plugin only.");
  const spaced = locateQuote(strategy, "- Storage growth is unbounded.");
  assert.equal(strategy.slice(spaced.from, spaced.to), "- Storage   growth is unbounded.");
});

test("reports a quote that is no longer in the strategy", () => {
  assert.equal(locateQuote(strategy, "This sentence was refined away."), null);
  assert.equal(locateQuote(strategy, "   "), null);
});

test("matches a shortened quote by its retained prefix", () => {
  const long = `${"word ".repeat(200)}end`;
  const note = formatReviewNote({ section: "S", quote: long, body: "b" });
  const [parsed] = parseReviewNotes(note);
  assert.ok(parsed.quote.endsWith("…"));
  assert.ok(parsed.quote.length <= MAX_QUOTE_CHARS + 2);
  assert.notEqual(locateQuote(long, parsed.quote), null);
});

test("names the nearest heading above a line", () => {
  const headings = [{ line: 0, number: "1", label: "Summary" }, { line: 5, number: "1.1", label: "Risks" }];
  assert.equal(sectionForLine(headings, 3), "1 Summary");
  assert.equal(sectionForLine(headings, 7), "1.1 Risks");
  assert.equal(sectionForLine([], 2), "");
});
