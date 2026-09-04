export function mapRangeThroughTransaction(range, transaction) {
  const from = transaction.mapping.mapResult(range.from, 1);
  const to = transaction.mapping.mapResult(range.to, -1);
  return { ...range, from: from.pos, to: to.pos, deleted: from.deleted || to.deleted };
}

export function mapAnnotationsThroughTransaction(annotations, transaction) {
  return annotations.map((annotation) => {
    const anchor = mapRangeThroughTransaction(annotation.anchor, transaction);
    return { ...annotation, anchor, anchorState: anchor.deleted ? "stale" : annotation.anchorState || "attached" };
  });
}
