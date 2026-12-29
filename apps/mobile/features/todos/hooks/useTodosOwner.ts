import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import type { Todo } from "@/lib/api";
import { getSessionGeneration } from "@/lib/auth/session";
import { allowReminderAlerts, askAlertsAgain, shouldTellAlertsOff } from "@/features/todos/model/reminderAlerts";
import { getTodoMutationState } from "@/features/todos/model/todoMutationState";
import { showPermissionOff } from "@/lib/permissionOff";
import { reportFailure } from "@/lib/sentry";
import { alertDialog } from "@/ui/overlay/dialogs";
import { useLatestRef } from "@/lib/latestRef";

export type TodosActionsParams = {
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

/**
 * Whose to-dos the actions change, and the checks and words every action shares: a change
 * from another account, session or visit applies nothing and says nothing.
 */
export function useTodosOwner({ token, userId, todos, getTodos,
  isCurrentSession = alwaysCurrent, isCurrentView = alwaysCurrent, setTodos, refresh,
}: TodosActionsParams) {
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

  // A to-do with a time asks for alerts before it saves, so its reminder sync may schedule; with
  // them off, that is said once per launch, with a way to allow them.
  const askForAlerts = useCallback(async (dueIso: string | null) => {
    if (!dueIso) return;
    const alerts = await allowReminderAlerts();
    if (alerts === "on" || !shouldTellAlertsOff()) return;
    const again = () => void askAlertsAgain().catch((error: unknown) => reportFailure("notification_ask", error));
    showPermissionOff(feedback, "notifications", alerts === "askable" ? again : null);
  }, [feedback]);
  const latestTodo = useCallback((id: string) => (getTodos?.() ?? todosRef.current).find((item) => item.id === id), [getTodos, todosRef]);
  const applyTodos = useCallback((update: (rows: Todo[]) => Todo[]) => {
    if (isSameOwner()) setTodos(update);
  }, [isSameOwner, setTodos]);
  // After a failed change only: a change that worked returns its row, which is applied
  // as is. Every change used to read the whole list again (code-health audit NET-16).
  const reconcile = useCallback(() => {
    if (isSameOwner()) void refresh({ silent: true, force: true, afterPending: true });
  }, [isSameOwner, refresh]);

  return {
    owner, mounted, todosRef, isSameOwner, canAct, editingTodo, editorRef, setEditingTodo,
    reportError, tell, askForAlerts, latestTodo, applyTodos, reconcile,
  };
}

export type TodosOwner = ReturnType<typeof useTodosOwner>;
