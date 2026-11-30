import { useCallback, type RefObject } from "react";
import { api, type RecurrenceRule, type SubtaskInput, type Todo } from "@/lib/api";
import { optimisticSubtasks, subtaskPayload, type SubtaskDraft } from "@/features/todos/model/subtasks";
import { dueFields, dueFieldsToSend, dueOfTodo, sameDue, type TodoDue } from "@/features/todos/model/dueDate";
import { markReminderIdsSeen } from "@/features/todos/model/reminderSeen";
import { buildOptimisticTodo, removeTodoById, replaceTodoById } from "@/features/todos/model/optimisticTodo";
import { beginTodoMutation } from "@/features/todos/model/todoMutationState";
import { DEFAULT_TOPIC } from "@/features/todos/model/todoTopics";
import { createAttemptKey, type CreateAttempts } from "@/features/todos/model/createAttempt";
import { todoErrorKey } from "@/features/todos/model/todoLimit";
import type { MutateRow } from "@/features/todos/hooks/useTodoRowSaves";
import type { TodosOwner } from "@/features/todos/hooks/useTodosOwner";

/** POST /todos under the create's own id, the same when the same to-do is saved again. */
async function sendCreate(
  attempts: CreateAttempts, token: string, content: string, topic: string, due: TodoDue | null,
  recurrenceRule: RecurrenceRule | null, subtasks: SubtaskInput[],
): Promise<Todo> {
  const sent = dueFieldsToSend(due);
  // Another checklist is another to-do: it gets its own create id, not the last attempt's.
  const attempt = createAttemptKey(content, topic, sent.due_at, sent.due_has_time, recurrenceRule, subtasks);
  const created = await api.createTodo(token, content, topic, {
    dueAt: sent.due_at, dueHasTime: sent.due_has_time, recurrenceRule, clientId: attempts.idFor(attempt), subtasks,
  });
  attempts.made(attempt);
  return created;
}

/** A new to-do: shown at once at the top, the server's row in its place once it lands. */
export function useCreateTodo(
  { token, userId, markSeenIds, attempts }: {
    token: string | null;
    userId: string | undefined;
    markSeenIds?: (ids: string[]) => Promise<void>;
    attempts: RefObject<CreateAttempts>;
  },
  { canAct, reportError, owner, applyTodos, isSameOwner, reconcile, askForAlerts, mounted }: TodosOwner,
) {
  return useCallback(async (
    content: string,
    due: TodoDue | null,
    onCreated: (created: Todo) => void,
    recurrence: RecurrenceRule | null = null,
    topic: string = DEFAULT_TOPIC,
    subtasks: readonly SubtaskDraft[] = [],
  ) => {
    if (!token || !canAct()) return;
    const trimmed = content.trim();
    if (!trimmed) return;
    if (due && !Number.isFinite(due.date.getTime())) {
      reportError("todos.error_create");
      return;
    }
    const shown = dueFields(due);
    await askForAlerts(due?.hasTime ? shown.due_at : null);
    if (!canAct()) return;
    const recurrenceRule = due ? recurrence : null;
    const nextTopic = topic.trim() || DEFAULT_TOPIC;
    const optimistic = buildOptimisticTodo({
      content: trimmed,
      topic: nextTopic,
      dueAt: shown.due_at, dueHasTime: shown.due_has_time, dueDate: shown.due_date,
      recurrenceRule,
      subtasks: optimisticSubtasks(subtasks),
    });
    const release = beginTodoMutation(owner.mutations, optimistic.id, "create");
    if (!release) return;
    applyTodos((rows) => [optimistic, ...rows]);
    try {
      const created = await sendCreate(
        attempts.current, token, trimmed, nextTopic, due, recurrenceRule, subtaskPayload(subtasks),
      );
      applyTodos((rows) => replaceTodoById(rows, optimistic.id, created));
      if (created.due_at && isSameOwner()) {
        if (markSeenIds) void markSeenIds([created.id]);
        else if (userId) void markReminderIdsSeen(userId, [created.id]);
      }
      // Its own page closes and lights it even after a blur: the page stays mounted.
      if (mounted.current && isSameOwner()) onCreated(created);
    } catch (error) {
      applyTodos((rows) => removeTodoById(rows, optimistic.id));
      reportError(todoErrorKey(error, "todos.error_create"));
      reconcile();
    } finally {
      release();
    }
  }, [token, canAct, reportError, owner, applyTodos, isSameOwner, markSeenIds, userId, reconcile, askForAlerts,
    attempts, mounted]);
}

/**
 * Saves content + due + repeat from the edit sheet. The todo argument must still be the open
 * target — a retained callback from a replaced target must not save (see
 * useTodosActionsSafety tests).
 */
export function useUpdateTodo(
  token: string | null,
  mutateRow: MutateRow,
  { canAct, owner, reportError, setEditingTodo, askForAlerts, editorRef }: TodosOwner,
) {
  return useCallback(async (
    todo: Todo,
    content: string,
    due: TodoDue | null,
    recurrence: RecurrenceRule | null,
    topic: string = todo.topic,
    closeOnSave = true,
    /** The edited checklist; left out, the saved one stays as it is. */
    subtasks?: readonly SubtaskDraft[],
  ): Promise<boolean> => {
    if (!token || !canAct()) return false;
    if (editorRef.current.owner !== owner || editorRef.current.value?.id !== todo.id) return false;
    const trimmed = content.trim();
    if (!trimmed) return false;
    if (due && !Number.isFinite(due.date.getTime())) {
      reportError("todos.error_due");
      return false;
    }
    const shown = dueFields(due);
    if (due?.hasTime && shown.due_at !== todo.due_at) {
      await askForAlerts(shown.due_at);
      if (!canAct()) return false;
    }
    const recurrenceRule = due ? recurrence : null;
    const nextTopic = topic.trim() || DEFAULT_TOPIC;
    const saved = await mutateRow(todo.id, (snapshot) => ({
      ...snapshot,
      content: trimmed,
      topic: nextTopic,
      ...shown,
      recurrence_rule: recurrenceRule,
      // A new time's reminder instant is the server's to work out: no alert until it answers.
      notify_at: sameDue(dueOfTodo(snapshot), due) ? snapshot.notify_at : null,
      ...(subtasks ? { subtasks: optimisticSubtasks(subtasks) } : {}),
    }),
      () => api.updateTodo(token, todo.id, {
        content: trimmed,
        topic: nextTopic,
        ...dueFieldsToSend(due, todo),
        recurrence_rule: recurrenceRule,
        ...(subtasks ? { subtasks: subtaskPayload(subtasks) } : {}),
      }), "todos.error_update");
    if (saved && closeOnSave && editorRef.current.value?.id === todo.id) setEditingTodo(null);
    return saved;
  }, [token, canAct, owner, reportError, mutateRow, setEditingTodo, askForAlerts, editorRef]);
}
