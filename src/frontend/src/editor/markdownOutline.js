// Heading outline with hierarchical numbering (1, 1.1, 1.2, 2) for editor TOCs.
export function extractHeadings(source) {
  const counts = new Map();
  const numbering = [];
  let rootLevel = null;
  return String(source).split(/\r?\n/).flatMap((text, line) => {
    const match = text.match(/^(#{1,6})\s+(.+?)\s*$/);
    if (!match) return [];
    const level = match[1].length;
    if (rootLevel === null) rootLevel = level;
    numbering[level] = (numbering[level] || 0) + 1;
    numbering.fill(0, level + 1);
    const label = match[2].replace(/[`*_~]/g, "").trim();
    const base = label.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || `heading-${line + 1}`;
    const count = counts.get(base) || 0;
    counts.set(base, count + 1);
    const number = numbering.slice(rootLevel, level + 1).filter(Boolean).join(".");
    return [{ label, level, line, number, id: count ? `${base}-${count + 1}` : base }];
  });
}
