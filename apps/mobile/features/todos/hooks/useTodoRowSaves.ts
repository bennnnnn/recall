import { useCallback } from "react";
import { api, type Todo } from "@/lib/api";
import { removeTodoById, replaceTodoById } from "@/features/todos/model/optimisticTodo";
import {
  beginTodoMutation, setQuietTodoMutation, untilChecklistSaved, untilRowSettles,
} from "@/features/todos/model/todoMutationState";
import { todoErrorKey } from "@/features/todos/model/todoLimit";
import type { TodosOwner } from "@/features/todos/hooks/useTodosOwner";

/**
 * One to-do's change, shown at once and put back if the server refuses (`mutateRow`), and its
 * sub-task ticks, saved in a chain of their own the row's changes wait for.
 */
export function useTodoRowSaves(
  token: string | null,
  { canAct, isSameOwner, latestTodo, owner, applyTodos, reportError, reconcile }: TodosOwner,
) {
  // Each to-do's sub-task saves, in order (`owner.mutations.checklistSaves`, shared by every
  // visit). A change to the to-do itself (an edit, a tick, a delete) waits for all of them
  // first, a line ticked while it waits included; one queued after such a change waits for it
  // in turn. Out of order, a repeating to-do ticked right after its lines got them written back
  // onto its next occurrence, and an edit's not-yet-saved line ids reached the server.
  const mutateRow = useCallback(async (
    id: string, change: (snapshot: Todo) => Todo | null,
    request: (snapshot: Todo) => Promise<Todo | null>, errorKey: string,
    kind: "row" | "toggle" = "row",
    // A batch begun on this screen goes on to its last row if the user leaves.
    allowed: () => boolean = canAct,
  ): Promise<boolean> => {
    if (!allowed() || owner.mutations.waitingIds.has(id)) return false;
    if (owner.mutations.checklistSaves.has(id)) {
      // Busy while it waits; begun on this screen, it still saves if the user leaves it.
      await untilChecklistSaved(owner.mutations, id);
      if (!isSameOwner()) return false;
    }
    const snapshot = latestTodo(id);
    if (!snapshot) return false;
    const release = beginTodoMutation(owner.mutations, id, kind);
    if (!release) return false;
    const optimistic = change(snapshot);
    applyTodos((rows) => optimistic ? replaceTodoById(rows, id, optimistic) : removeTodoById(rows, id));
    try {
      const updated = await request(snapshot);
      applyTodos((rows) => updated ? replaceTodoById(rows, id, updated) : removeTodoById(rows, id));
      return true;
    } catch (error) {
      applyTodos((rows) => replaceTodoById(rows, id, snapshot));
      reportError(todoErrorKey(error, errorKey));
      reconcile();
      return false;
    } finally {
      release();
    }
  }, [canAct, isSameOwner, latestTodo, owner, applyTodos, reportError, reconcile]);

  // A sub-task's tick: shown at once, saved in order with the to-do's others (each save sends
  // the checklist as it then is), the server's row applied once the last one lands.
  const handleToggleSubtask = useCallback((todo: Todo, subtaskId: string) => {
    if (!token || !canAct()) return;
    const flip = (row: Todo): Todo => ({
      ...row,
      subtasks: (row.subtasks ?? []).map((item) => (item.id === subtaskId ? { ...item, checked: !item.checked } : item)),
    });
    applyTodos((rows) => rows.map((row) => (row.id === todo.id ? flip(row) : row)));
    const mutations = owner.mutations;
    const entry = mutations.checklistSaves.get(todo.id) ?? { queued: 0, last: Promise.resolve() };
    entry.queued += 1;
    mutations.checklistSaves.set(todo.id, entry);
    setQuietTodoMutation(mutations, todo.id, true);
    entry.last = entry.last.then(async () => {
      await untilRowSettles(mutations, todo.id);
      const latest = latestTodo(todo.id);
      try {
        if (!latest) return;
        const saved = await api.updateTodo(token, todo.id, {
          subtasks: (latest.subtasks ?? []).map(({ id, content, checked }) => ({ id, content, checked })),
        });
        // The last save's row, unless a change to the to-do began meanwhile: its answer is newer.
        if (entry.queued === 1 && !mutations.pendingIds.has(todo.id)) {
          applyTodos((rows) => replaceTodoById(rows, todo.id, saved));
        }
      } catch (error) {
        reportError(todoErrorKey(error, "todos.error_update"));
        reconcile();
      } finally {
        entry.queued -= 1;
        if (entry.queued === 0) {
          mutations.checklistSaves.delete(todo.id);
          setQuietTodoMutation(mutations, todo.id, false);
        }
      }
    });
  }, [token, canAct, owner, applyTodos, latestTodo, reportError, reconcile]);

  return { mutateRow, handleToggleSubtask };
}

export type MutateRow = ReturnType<typeof useTodoRowSaves>["mutateRow"];
