import type { Subtask, SubtaskInput, Todo } from "@/lib/api";

/** The most lines one checklist holds; the server refuses more. */
export const MAX_SUBTASKS = 30;

/**
 * A checklist line being edited. `key` is the line's own while it is on screen (a new line
 * has no server id yet); `id` is the saved line's, kept so the server keeps it.
 */
export type SubtaskDraft = { key: string; id?: string; content: string; checked: boolean };

let nextKey = 0;
/** A key for a line made on this phone; never sent. */
export function newSubtaskKey(): string {
  nextKey += 1;
  return `new-subtask-${nextKey}`;
}

export function emptySubtaskDraft(): SubtaskDraft {
  return { key: newSubtaskKey(), content: "", checked: false };
}

/** A to-do's checklist as lines to edit. */
export function draftsOf(todo: Todo | null | undefined): SubtaskDraft[] {
  return (todo?.subtasks ?? []).map((item) => ({ key: item.id, id: item.id, content: item.content, checked: item.checked }));
}

/** The lines to send: trimmed, blank ones dropped, at most `MAX_SUBTASKS`. */
export function subtaskPayload(drafts: readonly SubtaskDraft[]): SubtaskInput[] {
  const lines: SubtaskInput[] = [];
  for (const draft of drafts) {
    const content = draft.content.trim();
    if (!content) continue;
    lines.push(draft.id ? { id: draft.id, content, checked: draft.checked } : { content, checked: draft.checked });
    if (lines.length === MAX_SUBTASKS) break;
  }
  return lines;
}

/** The lines as the list shows them before the server answers (a new line borrows its key). */
export function optimisticSubtasks(drafts: readonly SubtaskDraft[]): Subtask[] {
  return subtaskPayload(drafts).map((line, index) => ({
    id: line.id ?? `pending-subtask-${index}`,
    content: line.content,
    checked: line.checked,
  }));
}

/** The edited lines say the same as the saved checklist. */
export function sameSubtasks(drafts: readonly SubtaskDraft[], saved: readonly Subtask[] | undefined): boolean {
  const lines = subtaskPayload(drafts);
  const before = saved ?? [];
  if (lines.length !== before.length) return false;
  return lines.every((line, index) => {
    const old = before[index];
    return Boolean(old) && line.id === old?.id && line.content === old?.content && line.checked === old?.checked;
  });
}

/** How many of a to-do's sub-tasks are done, of how many; null when it has none. */
export function subtaskProgress(todo: Todo): { done: number; total: number } | null {
  const items = todo.subtasks ?? [];
  if (!items.length) return null;
  return { done: items.filter((item) => item.checked).length, total: items.length };
}
