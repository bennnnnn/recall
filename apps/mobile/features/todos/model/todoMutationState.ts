/** Account-scoped exclusion shared by To-do visits while requests settle. */
type TodoMutationState = {
  key: string;
  pendingIds: Set<string>;
  togglingIds: Set<string>;
  /** To-dos whose checklist is saving: a list read waits for them, but the row stays usable
   * (no spinner), so its other sub-tasks can be ticked meanwhile. */
  quietIds: Set<string>;
  /** Each to-do's sub-task saves, in order (`useTodoRowSaves`); shared, so every visit (the
   * To-do screen, Home's card) waits for the same chain. */
  checklistSaves: Map<string, { queued: number; last: Promise<void> }>;
  /** To-dos whose change waits for their sub-task saves first: shown busy meanwhile. */
  waitingIds: Set<string>;
  createId: string | null;
  listeners: Set<() => void>;
};
let current: TodoMutationState | undefined;

export function getTodoMutationState(key: string): TodoMutationState {
  if (current?.key !== key) current = {
    key, pendingIds: new Set(), togglingIds: new Set(), quietIds: new Set(), checklistSaves: new Map(), waitingIds: new Set(), createId: null, listeners: new Set(),
  };
  return current;
}

export function beginTodoMutation(
  state: TodoMutationState, id: string, kind: "row" | "toggle" | "create" = "row",
): (() => void) | null {
  if (state.pendingIds.has(id) || (kind === "create" && state.createId)) return null;
  state.pendingIds.add(id);
  if (kind === "toggle") state.togglingIds.add(id);
  if (kind === "create") state.createId = id;
  state.listeners.forEach((listener) => listener());
  return () => {
    state.pendingIds.delete(id);
    state.togglingIds.delete(id);
    if (state.createId === id) state.createId = null;
    state.listeners.forEach((listener) => listener());
  };
}

/** Anything a list read must wait for: an edit, a tick, or a checklist saving. */
export function hasPendingTodoMutations(state: TodoMutationState): boolean {
  return state.pendingIds.size > 0 || state.quietIds.size > 0;
}

/** A checklist save of `id` began (`true`) or ended; the list hears of it either way. */
export function setQuietTodoMutation(state: TodoMutationState, id: string, saving: boolean): void {
  if (saving) state.quietIds.add(id);
  else state.quietIds.delete(id);
  state.listeners.forEach((listener) => listener());
}

/** Settles once `id` has no edit, tick or delete in flight (at once when it has none). */
export function untilRowSettles(state: TodoMutationState, id: string): Promise<void> {
  if (!state.pendingIds.has(id)) return Promise.resolve();
  return new Promise((resolve) => {
    const changed = () => {
      if (state.pendingIds.has(id)) return;
      state.listeners.delete(changed);
      resolve();
    };
    state.listeners.add(changed);
  });
}

/** Settles once `id`'s sub-task saves have all landed, including any queued while it waited;
 * `id` counts as busy meanwhile (`waitingIds`). */
export async function untilChecklistSaved(state: TodoMutationState, id: string): Promise<void> {
  state.waitingIds.add(id);
  state.listeners.forEach((listener) => listener());
  try {
    for (let entry = state.checklistSaves.get(id); entry; entry = state.checklistSaves.get(id)) {
      await entry.last;
    }
  } finally {
    state.waitingIds.delete(id);
    state.listeners.forEach((listener) => listener());
  }
}

/** Settles once nothing is saving (`hasPendingTodoMutations`), or at once when `signal` aborts. */
export function untilNoMutations(state: TodoMutationState, signal?: AbortSignal): Promise<void> {
  if (!hasPendingTodoMutations(state) || signal?.aborted) return Promise.resolve();
  return new Promise((resolve) => {
    const changed = () => {
      if (hasPendingTodoMutations(state) && !signal?.aborted) return;
      state.listeners.delete(changed);
      signal?.removeEventListener("abort", changed);
      resolve();
    };
    state.listeners.add(changed);
    signal?.addEventListener("abort", changed);
  });
}
