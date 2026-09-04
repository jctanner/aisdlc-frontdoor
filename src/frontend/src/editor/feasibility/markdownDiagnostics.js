const unsupportedPatterns = [
  { code: "raw-html", pattern: /<\/?[A-Za-z][^>]*>/, message: "Raw HTML is not supported in the rich-text editor." },
  { code: "image", pattern: /!\[[^\]]*\]\([^)]*\)/, message: "Images are not supported in the rich-text editor." },
  { code: "footnote", pattern: /\[\^[^\]]+\]/, message: "Footnotes are not supported in the rich-text editor." },
];

export function diagnoseMarkdown(markdown) {
  const source = String(markdown || "");
  return unsupportedPatterns.filter(({ pattern }) => pattern.test(source)).map(({ code, message }) => ({ code, message }));
}
