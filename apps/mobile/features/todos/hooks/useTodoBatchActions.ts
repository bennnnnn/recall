import { useCallback } from "react";
import { useTranslation } from "react-i18next";
import { api } from "@/lib/api";
import { notifyDestructive } from "@/lib/haptics";
import { setQuietTodoMutation, untilNoMutations } from "@/features/todos/model/todoMutationState";
import { todoErrorKey } from "@/features/todos/model/todoLimit";
import { confirmDialog } from "@/ui/overlay/dialogs";
import type { MutateRow } from "@/features/todos/hooks/useTodoRowSaves";
import type { TodosActionsParams, TodosOwner } from "@/features/todos/hooks/useTodosOwner";

/** The key "Clear all done to-dos" holds the list's reads back under while it saves. */
const CLEAR_DONE_KEY = "clear-done";

/** Several to-dos at once: ticked off, deleted, or every done one cleared; one toast for each. */
export function useTodoBatchActions(
  { token, getTodos, refresh, mutateRow }: Pick<TodosActionsParams, "token" | "getTodos" | "refresh"> & {
    mutateRow: MutateRow;
  },
  { latestTodo, tell, canAct, todosRef, owner, applyTodos, reportError, isSameOwner }: TodosOwner,
) {
  const { t } = useTranslation();

  /** Ticks each off; a failure reports its error and puts that one back. */
  const handleMarkDone = useCallback(async (ids: string[]): Promise<void> => {
    if (!token || !canAct()) return;
    let done = 0;
    for (const id of ids) {
      const current = latestTodo(id);
      if (!current || current.checked) continue;
      const ok = await mutateRow(id, (snapshot) => ({
        ...snapshot,
        checked: true,
        updated_at: new Date().toISOString(),
      }), () => api.updateTodo(token, id, { checked: true }), "todos.error_update", "toggle", isSameOwner);
      if (ok) done += 1;
    }
    // One toast for the batch; a failure already said so.
    if (done === 1 && ids.length === 1) tell(t("todos.toast_done"), "check");
    else if (done > 0) tell(t("todos.toast_done_many", { count: done }), "check");
  }, [token, canAct, isSameOwner, latestTodo, mutateRow, tell, t]);

  // "Clear all done to-dos": asked first; the done ones leave the list at once and come back if
  // the server refuses. The server deletes older done ones the phone never read as well.
  const handleClearDone = useCallback(async () => {
    if (!token || !canAct()) return;
    const ok = await confirmDialog({
      title: t("todos.clear_done_confirm"),
      message: t("todos.clear_done_body"),
      cancelLabel: t("common.cancel"),
      confirmLabel: t("todos.clear_done_action"),
      destructive: true,
    });
    if (!ok || !canAct()) return;
    const mutations = owner.mutations;
    // A tick or untick still out would reach the server after the clear: what is done there
    // must be what is done here, so the clear waits for them.
    await untilNoMutations(mutations);
    if (!isSameOwner()) return;
    const done = (getTodos?.() ?? todosRef.current).filter((row) => row.checked);
    applyTodos((rows) => rows.filter((row) => !row.checked));
    setQuietTodoMutation(mutations, CLEAR_DONE_KEY, true);
    try {
      const { deleted } = await api.clearDoneTodos(token);
      if (deleted > 0) {
        notifyDestructive();
        tell(t("todos.toast_deleted_many", { count: deleted }), "trash");
      }
    } catch (error) {
      applyTodos((rows) => {
        const kept = new Set(rows.map((row) => row.id));
        return [...rows, ...done.filter((row) => !kept.has(row.id))];
      });
      reportError(todoErrorKey(error, "todos.error_clear_done"));
    } finally {
      setQuietTodoMutation(mutations, CLEAR_DONE_KEY, false);
      // Read again: "Show older completed" has nothing left to show.
      if (isSameOwner()) void refresh({ silent: true, force: true, afterPending: true });
    }
  }, [token, canAct, t, getTodos, todosRef, owner, applyTodos, tell, reportError, isSameOwner, refresh]);

  const handleDeleteMany = useCallback(async (ids: string[]) => {
    if (!token || !canAct()) return;
    let deletedAll = ids.length > 0;
    let deletedCount = 0;
    for (const id of ids) {
      const deleted = await mutateRow(id, () => null, async () => {
        await api.deleteTodo(token, id);
        return null;
      }, "todos.error_delete", "row", isSameOwner);
      deletedAll &&= deleted;
      if (deleted) deletedCount += 1;
    }
    // One haptic and one toast for the batch; a failure already says so.
    if (deletedAll) notifyDestructive();
    if (deletedCount > 0) tell(t("todos.toast_deleted_many", { count: deletedCount }), "trash");
  }, [token, canAct, isSameOwner, mutateRow, tell, t]);

  return { handleMarkDone, handleClearDone, handleDeleteMany };
}
