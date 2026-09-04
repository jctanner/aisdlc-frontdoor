import { Editor, getSchema } from "@tiptap/core";
import { Markdown } from "@tiptap/markdown";
import StarterKit from "@tiptap/starter-kit";
import { Table } from "@tiptap/extension-table";
import TableCell from "@tiptap/extension-table-cell";
import TableHeader from "@tiptap/extension-table-header";
import TableRow from "@tiptap/extension-table-row";
import TaskItem from "@tiptap/extension-task-item";
import TaskList from "@tiptap/extension-task-list";
import UniqueID from "@tiptap/extension-unique-id";
import { splitFrontmatter, joinFrontmatter } from "./markdownEnvelope";
import { protectedContentPlugin } from "./protectedRanges";

export const feasibilityExtensions = [StarterKit, Table, TableRow, TableHeader, TableCell, TaskList, TaskItem, UniqueID.configure({ types: ["paragraph", "heading", "blockquote", "codeBlock", "listItem", "tableRow"] }), Markdown];

export function createFeasibilityEditor({ markdown, lockedRanges = [], onReject } = {}) {
  const envelope = splitFrontmatter(markdown);
  return {
    frontmatter: envelope.frontmatter,
    editor: new Editor({
      extensions: [
        ...feasibilityExtensions,
        protectedContentPlugin({ lockedRanges, onReject }),
      ],
      content: envelope.content,
      contentType: "markdown",
    }),
  };
}

export function markdownFromEditor(editor, frontmatter = "") {
  return joinFrontmatter(frontmatter, editor.getMarkdown());
}

export function schemaForFeasibility() {
  return getSchema(feasibilityExtensions);
}
