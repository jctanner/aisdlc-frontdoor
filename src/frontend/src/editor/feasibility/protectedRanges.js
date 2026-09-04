import { Extension } from "@tiptap/core";
import { Plugin, PluginKey } from "@tiptap/pm/state";

export const protectedRangesKey = new PluginKey("protected-content");

function transactionChanges(transaction) {
  const changes = [];
  transaction.mapping.maps.forEach((map) => {
    for (let index = 0; index < map.ranges.length; index += 3) {
      const from = map.ranges[index];
      const oldSize = map.ranges[index + 1];
      const to = from + oldSize;
      changes.push({ from, to });
    }
  });
  return changes;
}

function intersects(change, locked) {
  // Treat insertion at either boundary as protected to avoid ambiguous range
  // affinity until the editor has user-tested boundary behavior.
  return change.from <= locked.to && change.to >= locked.from;
}

export function protectedContentPlugin({ lockedRanges = [], onReject } = {}) {
  return Extension.create({
    name: "protectedContent",
    addProseMirrorPlugins() {
      return [new Plugin({
        key: protectedRangesKey,
        filterTransaction(transaction) {
          if (!transaction.docChanged) return true;
          const blocked = transactionChanges(transaction).some((change) => lockedRanges.some((locked) => intersects(change, locked)));
          if (blocked) {
            onReject?.("This content is locked and cannot be changed.");
            return false;
          }
          return true;
        },
      })];
    },
  });
}
