const FRONTMATTER_PATTERN = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/;

export function splitFrontmatter(markdown) {
  const source = String(markdown || "");
  const match = source.match(FRONTMATTER_PATTERN);
  if (!match) return { frontmatter: "", content: source };
  return { frontmatter: `${match[0].replace(/\r?\n$/, "")}\n`, content: source.slice(match[0].length) };
}

export function joinFrontmatter(frontmatter, content) {
  const envelope = String(frontmatter || "");
  return envelope ? `${envelope.replace(/\r?\n?$/, "\n")}${String(content || "")}` : String(content || "");
}

export function normalizeMarkdown(markdown) {
  return String(markdown || "").replace(/\r\n/g, "\n").trim();
}
