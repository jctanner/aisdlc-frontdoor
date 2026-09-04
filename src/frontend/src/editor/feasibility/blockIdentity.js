const BLOCK_TYPES = new Set(["paragraph", "heading", "blockquote", "codeBlock", "listItem", "tableRow"]);

export function addStableBlockIds(json, nextId = (() => {
  let counter = 0;
  return () => `block-${++counter}`;
})()) {
  if (!json || typeof json !== "object") return json;
  if (Array.isArray(json)) return json.map((item) => addStableBlockIds(item, nextId));
  const copy = { ...json };
  if (BLOCK_TYPES.has(copy.type)) copy.attrs = { ...(copy.attrs || {}), blockId: copy.attrs?.blockId || nextId() };
  if (copy.content) copy.content = copy.content.map((child) => addStableBlockIds(child, nextId));
  return copy;
}

export function stripGeneratedBlockIds(json) {
  if (!json || typeof json !== "object") return json;
  if (Array.isArray(json)) return json.map(stripGeneratedBlockIds);
  const entries = Object.entries(json).filter(([key]) => key !== "blockId").map(([key, value]) => [key, stripGeneratedBlockIds(value)]);
  return Object.fromEntries(entries.filter(([key, value]) => key !== "attrs" || Object.keys(value || {}).length > 0));
}

export function logicalLineRanges(doc) {
  const ranges = [];
  doc.descendants((node, pos) => {
    if (!node.isTextblock) return;
    let lineStart = pos + 1;
    let cursor = lineStart;
    node.forEach((child) => {
      if (child.type.name === "hardBreak") {
        ranges.push({ from: lineStart, to: cursor, blockId: node.attrs.blockId || null });
        cursor += child.nodeSize;
        lineStart = cursor;
      } else cursor += child.nodeSize;
    });
    ranges.push({ from: lineStart, to: cursor, blockId: node.attrs.blockId || null });
  });
  return ranges;
}
