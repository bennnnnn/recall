import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { api, type RecurrenceRule, type SubtaskInput, type Todo } from "@/lib/api";
import { optimisticSubtasks, subtaskPayload, type SubtaskDraft } from "@/features/todos/model/subtasks";
import { getSessionGeneration } from "@/lib/auth";
import { notifyDestructive } from "@/lib/haptics";
import { dueFields, dueFieldsToSend, dueOfTodo, sameDue, type TodoDue } from "@/features/todos/model/dueDate";
import { allowReminderAlerts, shouldTellAlertsOff } from "@/features/todos/model/reminderAlerts";
import { markReminderIdsSeen } from "@/features/todos/model/reminderSeen";
import { buildOptimisticTodo, removeTodoById, replaceTodoById } from "@/features/todos/model/optimisticTodo";
import {
  beginTodoMutation,
  getTodoMutationState,
  setQuietTodoMutation,
  untilRowSettles,
} from "@/features/todos/model/todoMutationState";
import { DEFAULT_TOPIC } from "@/features/todos/model/todoTopics";
import { createAttemptKey, createAttempts, type CreateAttempts } from "@/features/todos/model/createAttempt";
import { todoErrorKey } from "@/features/todos/model/todoLimit";
import { alertDialog, confirmDialog, offerSettings } from "@/ui/overlay/dialogs";
import { useLatestRef } from "@/lib/latestRef";

type Params = {
  token: string | null;
  userId: string | undefined;
  todos: Todo[];
  getTodos?: () => Todo[];
  isCurrentSession?: () => boolean;
  isCurrentView?: () => boolean;
  markSeenIds?: (ids: string[]) => Promise<void>;
  setTodos: React.Dispatch<React.SetStateAction<Todo[]>>;
  refresh: (opts?: { silent?: boolean; force?: boolean; afterPending?: boolean }) => Promise<void>;
};
const alwaysCurrent = () => true;
/** The key "Clear all done to-dos" holds the list's reads back under while it saves. */
const CLEAR_DONE_KEY = "clear-done";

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

export function useTodosActions({ token, userId, todos, getTodos,
  isCurrentSession = alwaysCurrent, isCurrentView = alwaysCurrent, markSeenIds,
  setTodos, refresh,
}: Params) {
  const { t } = useTranslation();
  const feedback = useActionFeedbackOptional();
  const session = getSessionGeneration();
  const signedIn = Boolean(token);
  const owner = useMemo(() => ({ session, signedIn, userId,
    mutations: getTodoMutationState(`${session}:${userId ?? ""}`),
  }), [session, signedIn, userId]);
  const ownerRef = useLatestRef(owner);
  const todosRef = useLatestRef(todos);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const isSameOwner = useCallback(() => owner.signedIn && ownerRef.current === owner &&
    getSessionGeneration() === owner.session && isCurrentSession(), [owner, isCurrentSession, ownerRef]);
  const canAct = useCallback(() => mounted.current && isSameOwner() && isCurrentView(),
    [isSameOwner, isCurrentView]);
  const [, redraw] = useState(0);
  const attempts = useRef(createAttempts()); // Save again after a lost answer: the draft's same id.
  useEffect(() => {
    const changed = () => { if (mounted.current && isSameOwner()) redraw((value) => value + 1); };
    owner.mutations.listeners.add(changed);
    return () => { owner.mutations.listeners.delete(changed); };
  }, [owner, isSameOwner]);
  const [editorState, setEditorState] = useState<{ owner: typeof owner; value: Todo | null }>({ owner, value: null });
  const editorRef = useRef(editorState);
  const editingTodo = editorState.owner === owner ? editorState.value : null;
  const setEditingTodo = useCallback((todo: Todo | null) => {
    if (!canAct()) return;
    const next = { owner, value: todo };
    editorRef.current = next;
    setEditorState(next);
  }, [canAct, owner]);
  const reportError = useCallback((bodyKey: string) => {
    if (!canAct()) return;
    if (feedback) feedback.error(t(bodyKey));
    else void alertDialog({ title: t("todos.error"), message: t(bodyKey) });
  }, [canAct, feedback, t]);
  // What a change did, said once it saved: the same words on the home and on To-do.
  const tell = useCallback((message: string, icon: "check" | "circle" | "trash") => {
    if (!canAct() || !feedback) return;
    if (icon === "check") feedback.success(message, { icon });
    else feedback.info(message, { icon });
  }, [canAct, feedback]);

  // A to-do with a time asks for alerts before it saves, so its reminder sync may schedule; one the
  // phone refused is told once per session, with a way to Settings (Not now to Recall is an answer).
  const askForAlerts = useCallback(async (dueIso: string | null) => {
    if (!dueIso || (await allowReminderAlerts()) !== "off" || !shouldTellAlertsOff()) return;
    void offerSettings("notifications");
  }, []);
  const latestTodo = useCallback((id: string) => (getTodos?.() ?? todosRef.current).find((item) => item.id === id), [getTodos, todosRef]);
  const applyTodos = useCallback((update: (rows: Todo[]) => Todo[]) => {
    if (isSameOwner()) setTodos(update);
  }, [isSameOwner, setTodos]);
  // After a failed change only: a change that worked returns its row, which is applied
  // as is. Every change used to read the whole list again (code-health audit NET-16).
  const reconcile = useCallback(() => {
    if (isSameOwner()) void refresh({ silent: true, force: true, afterPending: true });
  }, [isSameOwner, refresh]);

  // Each to-do's sub-task saves, in order. A change to the to-do itself (an edit, a tick, a
  // delete) waits for them first; one queued after such a change waits for it in turn. Out of
  // order, a repeating to-do ticked right after its lines got them written back onto its next
  // occurrence, and an edit's not-yet-saved line ids reached the server.
  const checklistSaves = useRef(new Map<string, { queued: number; last: Promise<void> }>());
  const mutateRow = useCallback(async (
    id: string, change: (snapshot: Todo) => Todo | null,
    request: (snapshot: Todo) => Promise<Todo | null>, errorKey: string,
    kind: "row" | "toggle" = "row",
  ): Promise<boolean> => {
    if (!canAct()) return false;
    const checklist = checklistSaves.current.get(id)?.last;
    if (checklist) {
      await checklist;
      if (!canAct()) return false;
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
  }, [canAct, latestTodo, owner, applyTodos, reportError, reconcile]);

  const handleCreateTodo = useCallback(async (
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
  }, [token, canAct, reportError, owner, applyTodos, isSameOwner, markSeenIds, userId, reconcile, askForAlerts]);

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
    const entry = checklistSaves.current.get(todo.id) ?? { queued: 0, last: Promise.resolve() };
    entry.queued += 1;
    checklistSaves.current.set(todo.id, entry);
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
          checklistSaves.current.delete(todo.id);
          setQuietTodoMutation(mutations, todo.id, false);
        }
      }
    });
  }, [token, canAct, owner, applyTodos, latestTodo, reportError, reconcile]);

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
      }, "todos.error_delete");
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

  // Saves content + due + repeat from the edit sheet. The todo argument must
  // still be the open target — a retained callback from a replaced target
  // must not save (see useTodosActionsSafety tests).
  const handleUpdateTodo = useCallback(async (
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
  }, [token, canAct, owner, reportError, mutateRow, setEditingTodo, askForAlerts]);

  /** Ticks each off; true when every one that was open saved (a failure reported its error). */
  const handleMarkDone = useCallback(async (ids: string[]): Promise<boolean> => {
    if (!token) return false;
    let saved = true;
    let done = 0;
    for (const id of ids) {
      const current = latestTodo(id);
      if (!current || current.checked) continue;
      const ok = await mutateRow(id, (snapshot) => ({
        ...snapshot,
        checked: true,
        updated_at: new Date().toISOString(),
      }), () => api.updateTodo(token, id, { checked: true }), "todos.error_update", "toggle");
      saved = saved && ok;
      if (ok) done += 1;
    }
    // One toast for the batch; a failure already said so.
    if (done === 1 && ids.length === 1) tell(t("todos.toast_done"), "check");
    else if (done > 0) tell(t("todos.toast_done_many", { count: done }), "check");
    return saved;
  }, [token, latestTodo, mutateRow, tell, t]);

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
    const done = (getTodos?.() ?? todosRef.current).filter((row) => row.checked);
    const mutations = owner.mutations;
    applyTodos((rows) => rows.filter((row) => !row.checked));
    setQuietTodoMutation(mutations, CLEAR_DONE_KEY, true);
    try {
      const { deleted } = await api.clearDoneTodos(token);
      if (deleted > 0) {
        notifyDestructive();
        tell(t("todos.toast_deleted_many", { count: deleted }), "trash");
      }
    } catch (error) {
      applyTodos((rows) => [...rows, ...done.filter((row) => !rows.some((kept) => kept.id === row.id))]);
      reportError(todoErrorKey(error, "todos.error_delete"));
    } finally {
      setQuietTodoMutation(mutations, CLEAR_DONE_KEY, false);
      // Read again: "Show older completed" has nothing left to show.
      if (isSameOwner()) void refresh({ silent: true, force: true, afterPending: true });
    }
  }, [token, canAct, t, getTodos, todosRef, owner, applyTodos, tell, reportError, isSameOwner, refresh]);

  const handleDeleteMany = useCallback(async (ids: string[]) => {
    if (!token) return;
    let deletedAll = ids.length > 0;
    let deletedCount = 0;
    for (const id of ids) {
      const deleted = await mutateRow(id, () => null, async () => {
        await api.deleteTodo(token, id);
        return null;
      }, "todos.error_delete");
      deletedAll &&= deleted;
      if (deleted) deletedCount += 1;
    }
    // One haptic and one toast for the batch; a failure already says so.
    if (deletedAll) notifyDestructive();
    if (deletedCount > 0) tell(t("todos.toast_deleted_many", { count: deletedCount }), "trash");
  }, [token, mutateRow, tell, t]);

  return {
    togglingId: owner.mutations.togglingIds.values().next().value ?? null,
    busyTodoIds: new Set(owner.mutations.pendingIds),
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
