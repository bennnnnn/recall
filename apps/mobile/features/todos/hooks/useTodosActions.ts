import { useCallback, useRef } from "react";
import { useTranslation } from "react-i18next";
import { api, type Todo } from "@/lib/api";
import { notifyDestructive } from "@/lib/haptics";
import { createAttempts } from "@/features/todos/model/createAttempt";
import { confirmDialog } from "@/ui/overlay/dialogs";
import { useTodoBatchActions } from "@/features/todos/hooks/useTodoBatchActions";
import { useTodoRowSaves } from "@/features/todos/hooks/useTodoRowSaves";
import { useCreateTodo, useUpdateTodo } from "@/features/todos/hooks/useTodoSaves";
import { useTodosOwner, type TodosActionsParams } from "@/features/todos/hooks/useTodosOwner";

export function useTodosActions(params: TodosActionsParams) {
  const { token, userId, getTodos, markSeenIds, refresh } = params;
  const { t } = useTranslation();
  const scope = useTodosOwner(params);
  const { owner, canAct, latestTodo, tell, editingTodo, setEditingTodo } = scope;
  const attempts = useRef(createAttempts()); // Save again after a lost answer: the draft's same id.
  const { mutateRow, handleToggleSubtask } = useTodoRowSaves(token, scope);
  const handleCreateTodo = useCreateTodo({ token, userId, markSeenIds, attempts }, scope);
  const handleUpdateTodo = useUpdateTodo(token, mutateRow, scope);
  const { handleMarkDone, handleClearDone, handleDeleteMany } = useTodoBatchActions(
    { token, getTodos, refresh, mutateRow }, scope,
  );

  const handleToggle = useCallback(async (todo: Todo) => {
    if (!token) return;
    const wasChecked = latestTodo(todo.id)?.checked ?? todo.checked;
    const saved = await mutateRow(todo.id, (snapshot) => ({
      ...snapshot,
      checked: !snapshot.checked,
      updated_at: snapshot.checked ? snapshot.updated_at : new Date().toISOString(),
    }),
      (snapshot) => api.updateTodo(token, todo.id, { checked: !snapshot.checked }), "todos.error_update", "toggle");
    if (saved) tell(t(wasChecked ? "todos.toast_undone" : "todos.toast_done"), wasChecked ? "circle" : "check");
  }, [token, latestTodo, mutateRow, tell, t]);

  const handleDeleteItem = useCallback((todo: Todo) => {
    if (!token || !canAct() || owner.mutations.pendingIds.has(todo.id)) return;
    const current = latestTodo(todo.id);
    if (!current) return;
    void confirmDialog({
      title: t("todos.delete_confirm"),
      message: t("todos.delete_confirm_body", { title: current.content }),
      cancelLabel: t("common.cancel"),
      confirmLabel: t("common.delete"),
      destructive: true,
    }).then(async (ok) => {
      if (!ok) return;
      const deleted = await mutateRow(todo.id, () => null, async () => {
        await api.deleteTodo(token, todo.id);
        return null;
      }, "common.delete_failed");
      if (!deleted) return;
      notifyDestructive();
      tell(t("todos.toast_deleted"), "trash");
    });
  }, [token, canAct, owner, latestTodo, t, mutateRow, tell]);

  const openTodoEditor = useCallback((todo: Todo) => {
    if (!canAct() || owner.mutations.pendingIds.has(todo.id)) return;
    const current = latestTodo(todo.id);
    if (!current) return;
    setEditingTodo(current);
  }, [canAct, owner, latestTodo, setEditingTodo]);

  const closeTodoEditor = useCallback(() => {
    setEditingTodo(null);
  }, [setEditingTodo]);

  return {
    togglingId: owner.mutations.togglingIds.values().next().value ?? null,
    busyTodoIds: new Set([...owner.mutations.pendingIds, ...owner.mutations.waitingIds]),
    editingTodo,
    savingTodo: owner.mutations.createId !== null,
    handleCreateTodo, handleToggle, handleToggleSubtask, handleDeleteItem, handleClearDone,
    // A new to-do's sheet: its own create id (a lost answer's held id returned the old row).
    startNewTodo: () => { attempts.current = createAttempts(); closeTodoEditor(); },
    openTodoEditor,
    closeTodoEditor,
    handleUpdateTodo,
    handleMarkDone,
    handleDeleteMany,
  };
}
