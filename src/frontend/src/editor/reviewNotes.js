// Review notes: comments on the strategy, stored as quoted text inside the
// Staff Engineer / SME input. The SME input stays the only record, so
// refinement reads the notes with no extra input, and a note's anchor is its
// quote: it is located by text, not by line number, and a note whose quote no
// longer appears in the strategy is reported rather than misplaced.

const HEADER = /^\*\*Review note — (.+?)\*\*[ \t]*$/;
export const MAX_QUOTE_CHARS = 400;
const ELLIPSIS = " …";

export function formatReviewNote({ section, quote, body }) {
  let text = String(quote || "").trim();
  if (text.length > MAX_QUOTE_CHARS) text = `${text.slice(0, MAX_QUOTE_CHARS).trimEnd()}${ELLIPSIS}`;
  const quoted = text.split(/\r?\n/).map((line) => (line.trim() ? `> ${line}` : ">")).join("\n");
  // A level-1 or level-2 heading would end the SME section in the strategy file.
  const safeBody = String(body || "").trim().split(/\r?\n/).map((line) => line.replace(/^#{1,2}(\s)/, "###$1")).join("\n");
  return `**Review note — ${section || "Strategy"}**\n${quoted}\n\n${safeBody}`;
}

export function appendReviewNote(draft, note) {
  const base = String(draft || "").replace(/\s+$/, "");
  return base ? `${base}\n\n${note}\n` : `${note}\n`;
}

export function parseReviewNotes(draft) {
  const notes = [];
  let offset = 0;
  let current = null;
  for (const line of String(draft || "").split("\n")) {
    const header = line.match(HEADER);
    if (header) {
      current = { id: `note-${notes.length + 1}`, section: header[1].trim(), from: offset, quoteLines: [], inQuote: true };
      notes.push(current);
    } else if (current?.inQuote) {
      if (line.startsWith(">")) current.quoteLines.push(line.replace(/^> ?/, ""));
      else current.inQuote = false;
    }
    offset += line.length + 1;
  }
  return notes.map(({ quoteLines, inQuote, ...note }) => ({ ...note, quote: quoteLines.join("\n") }));
}

// Find a quote in the strategy, ignoring whitespace differences. A quote that
// was shortened on capture matches by its retained prefix.
export function locateQuote(source, quote) {
  const text = String(quote || "").replace(/\s*…$/, "").trim();
  const tokens = text.split(/\s+/).filter(Boolean);
  if (!tokens.length) return null;
  const pattern = new RegExp(tokens.map((token) => token.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+"));
  const match = pattern.exec(String(source || ""));
  return match ? { from: match.index, to: match.index + match[0].length } : null;
}

// The nearest heading at or above a 0-based line, as "8.2.1 Heading".
export function sectionForLine(headings, line) {
  const heading = [...headings].reverse().find((candidate) => candidate.line <= line);
  return heading ? `${heading.number} ${heading.label}` : "";
}
