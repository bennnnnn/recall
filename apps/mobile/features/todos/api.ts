import { request, requestRevalidated } from "@/lib/api/client";
import { apiPath, withQuery } from "@/lib/api/path";
import type { Page, RecurrenceRule, SubtaskInput, Todo } from "@/lib/api/types";

/** Completed to-dos older than this stay on the server until the list asks for them. */
const RECENT_COMPLETED_DAYS = 30;

/** The API's largest to-do page (`modules/todos/api.py`); a larger `limit` is refused. */
const TODO_PAGE_SIZE = 200;

type TodoPage = Page<Todo> & { older_completed?: boolean };

/** The list, and whether older completed to-dos were left out of it. */
export type TodoList = { todos: Todo[]; olderCompleted: boolean };

/** The rows a confirmed reminder card wrote; `todos` is null when another tap saved it first. */
type ReminderProposalSaved = { items: unknown[]; todos: Todo[] | null; deleted_ids: string[] };

/**
 * Open to-dos and those completed in the last 30 days, or every row with
 * `allCompleted`. The whole list, completed rows of years ago included, was
 * downloaded on every visit (code-health audit NET-16); each page is now also
 * revalidated by its ETag, so an unchanged list costs a 304.
 */
async function listTodos(
  token: string,
  options?: { signal?: AbortSignal; allCompleted?: boolean },
): Promise<TodoList> {
  const rows = new Map<string, Todo>();
  const visitedCursors = new Set<string>();
  let cursor: string | null = null;
  let olderCompleted = false;
  for (;;) {
    const page: TodoPage = await requestRevalidated<TodoPage>(
      withQuery("/todos/page", {
        limit: TODO_PAGE_SIZE,
        completed_days: options?.allCompleted ? undefined : RECENT_COMPLETED_DAYS,
        cursor,
      }),
      token,
      { signal: options?.signal },
    );
    if (cursor === null) olderCompleted = page.older_completed === true;
    page.items.forEach((row) => rows.set(row.id, row));
    if (page.next_cursor === null) return { todos: [...rows.values()], olderCompleted };
    if (visitedCursors.has(page.next_cursor)) throw new Error("Todo pagination did not advance");
    visitedCursors.add(page.next_cursor);
    cursor = page.next_cursor;
  }
}

export const todosApi = {
  listTodos,
  createTodo: (
    token: string,
    content: string,
    topic = "General",
    options?: {
      chatId?: string;
      dueAt?: string | null;
      /** False: only `dueAt`'s day counts, with no time and no reminder. */
      dueHasTime?: boolean;
      recurrenceRule?: Todo["recurrence_rule"];
      /** This create's own id, the same on a retry: the server makes it once. */
      clientId?: string;
      /** Its checklist; blank lines already dropped. */
      subtasks?: SubtaskInput[];
    },
  ) =>
    request<Todo>("/todos", token, {
      method: "POST",
      body: JSON.stringify({
        content,
        topic,
        chat_id: options?.chatId ?? null,
        due_at: options?.dueAt ?? undefined,
        due_has_time: options?.dueHasTime ?? undefined,
        recurrence_rule: options?.recurrenceRule ?? undefined,
        client_id: options?.clientId ?? undefined,
        subtasks: options?.subtasks?.length ? options.subtasks : undefined,
      }),
    }),
  updateTodo: (
    token: string,
    id: string,
    patch: Partial<
      Pick<
        Todo,
        | "content"
        | "topic"
        | "checked"
        | "due_at"
        | "due_has_time"
        | "recurrence_rule"
        | "sort_order"
      >
    > & {
      /** The whole checklist, replacing the saved one; left out, it stays as it is. */
      subtasks?: SubtaskInput[];
    },
  ) =>
    request<Todo>(apiPath`/todos/${id}`, token, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  deleteTodo: (token: string, id: string) =>
    request<void>(apiPath`/todos/${id}`, token, { method: "DELETE" }),
  /** Every done to-do, older ones this phone has not read included: how many went. */
  clearDoneTodos: (token: string) =>
    request<{ deleted: number }>("/todos/done", token, { method: "DELETE" }),
  /**
   * The notify_at a to-do due at `dueAt` would get if it were saved now: the editor's
   * "Remind at" for a due time it has not saved. The server's lead time and quiet hours.
   */
  previewReminder: (
    token: string,
    dueAt: string,
    recurrenceRule: RecurrenceRule | null,
    signal?: AbortSignal,
  ) =>
    request<{ notify_at: string | null }>(
      withQuery("/todos/reminder-preview", { due_at: dueAt, recurrence_rule: recurrenceRule }),
      token,
      { signal },
    ),
  /** Save the reminder change a chat card offered. A second tap is a no-op. */
  confirmReminderProposal: (token: string, proposalId: string) =>
    request<ReminderProposalSaved>(
      apiPath`/todos/proposals/${proposalId}/confirm`,
      token,
      { method: "POST" },
    ),
};
