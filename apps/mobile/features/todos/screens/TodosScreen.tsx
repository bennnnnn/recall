import { type ComponentProps, type RefObject, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocalSearchParams, usePreventRemove } from "expo-router";
import { Keyboard, View, type HostInstance } from "react-native";
import { useTranslation } from "react-i18next";

import { AddFab } from "@/ui/controls/AddFab";
import { SkeletonList } from "@/ui/feedback/SkeletonLoader";
import { TodosListHeader } from "@/features/todos/components/TodosListHeader";
import { TodoDetailMenu } from "@/features/todos/components/TodoDetailMenu";
import { TodoEditorSheet, type TodoEditorHandle } from "@/features/todos/components/TodoEditorSheet";
import { TodoQuickAdd } from "@/features/todos/components/TodoQuickAdd";
import { TodoSelectionBar } from "@/features/todos/components/TodoSelectionBar";
import { TodosScrollList } from "@/features/todos/components/TodosScrollList";
import { TodosListMenu } from "@/features/todos/components/TodosListMenu";
import { makeTodosStyles } from "@/features/todos/components/todosStyles";
import { useTodosActions } from "@/features/todos/hooks/useTodosActions";
import { useLingeringTicks } from "@/features/todos/hooks/useLingeringTicks";
import { useTodosHeader } from "@/features/todos/hooks/useTodosHeader";
import { useTodoReveal } from "@/features/todos/hooks/useTodoReveal";
import { useTodosFocusRefresh } from "@/features/todos/hooks/useTodosFocusRefresh";
import { useAccountViewOwner } from "@/hooks/useAccountViewOwner";
import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";
import { useAuth } from "@/contexts/AuthContext";
import { useTodos } from "@/features/todos/context/TodosContext";
import { buildTodoListRows } from "@/features/todos/model/todoListRows";
import type { Todo } from "@/lib/api";
import { routeServerId } from "@/lib/serverId";
import { useTheme } from "@/lib/theme/colors";
import { confirmDialog } from "@/ui/overlay/dialogs";
import { SheetCover } from "@/ui/overlay/Sheet";

export default function TodosScreen() {
  const view = useAccountViewOwner();
  return <TodosContent key={view.key} isCurrentView={view.isCurrent} />;
}

function TodosContent({ isCurrentView }: { isCurrentView: () => boolean }) {
  const { token, user, updateUser } = useAuth();
  const { t } = useTranslation();
  const C = useTheme();
  const s = useMemo(() => makeTodosStyles(C), [C]);
  const { highlight } = useLocalSearchParams<{ highlight?: string }>();
  const {
    todos,
    setTodos,
    loading, loaded,
    error,
    refresh,
    markSeenIds,
    getTodos,
    isCurrentSession,
    readTodosAt,
    olderCompleted,
    showOlderCompleted,
    now,
  } = useTodos();
  const [editorOpen, setEditorOpen] = useState(false);
  const [pullRefreshing, setPullRefreshing] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [detailMenu, setDetailMenu] = useState(false);
  const editRef = useRef<TodoEditorHandle>(null);
  /** Header ⋮ — both the list menu and the detail menu drop from it. */
  const menuAnchorRef = useRef<HostInstance>(null);
  const [selecting, setSelecting] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const refreshingRef = useRef(false);

  const showTodosEmptyHero = todos.length === 0 && !olderCompleted;
  // Nothing open: a line over the folded Completed heading, which alone read as an empty page.
  const allDone = !showTodosEmptyHero && todos.every((todo) => todo.checked);
  const { completedOpen, toggleCompleted, revealId, reveal, revealed } = useTodoReveal();

  const editingIdRef = useRef<string | null>(null);
  const actions = useTodosActions({
    token,
    userId: user?.id,
    todos,
    getTodos,
    isCurrentSession,
    isCurrentView,
    markSeenIds,
    setTodos,
    refresh,
  });
  const leaveSelection = useCallback(() => {
    setSelecting(false);
    setSelectedIds([]);
  }, []);

  const openedHighlight = useRef<string | null>(null);
  const highlightId = routeServerId(Array.isArray(highlight) ? highlight[0] : highlight);
  useTodosFocusRefresh({ refresh, todos, loaded, highlightId: highlightId ?? null });
  useEffect(() => {
    if (!highlightId || openedHighlight.current === highlightId || !isCurrentView()) return;
    const todo = todos.find((item) => item.id === highlightId);
    if (!todo) return;
    openedHighlight.current = highlightId;
    setMenuOpen(false);
    setDetailMenu(false);
    setEditorOpen(false);
    // Its row, lit, is on screen when the user comes back from its page to the list.
    reveal(todo);
    actions.openTodoEditor(todo);
  }, [highlightId, todos, actions, isCurrentView, reveal]);

  const editingId = actions.editingTodo?.id ?? null;
  const closeEditor = actions.closeTodoEditor;
  useEffect(() => {
    if (!editingId) return;
    if (!todos.some((row) => row.id === editingId)) {
      setDetailMenu(false);
      closeEditor();
    }
  }, [editingId, todos, closeEditor]);

  const detailOpen = editingId != null;
  const leaveDetail = useCallback(() => {
    setDetailMenu(false);
    editRef.current?.leave();
  }, []);
  // Back from a to-do's page returns to the list; any other navigation goes ahead.
  usePreventRemove(detailOpen, ({ data, repeat }) => {
    const type = data.action.type;
    if (type === "GO_BACK" || type === "POP") leaveDetail();
    else repeat();
  });
  const onHeaderMenu = () => {
    Keyboard.dismiss();
    if (detailOpen && editingId) {
      setDetailMenu((open) => !open);
      return;
    }
    if (selecting) {
      leaveSelection();
      return;
    }
    setMenuOpen((open) => !open);
  };

  useTodosHeader({
    detailOpen, editingId, selecting, covered: editorOpen, menuAnchorRef,
    onLeaveDetail: leaveDetail, onMenu: onHeaderMenu,
  });

  const onPullRefresh = useCallback(async () => {
    if (!isCurrentView() || refreshingRef.current) return;
    refreshingRef.current = true;
    setPullRefreshing(true);
    try {
      await refresh({ silent: true, force: true });
    } finally {
      refreshingRef.current = false;
      setPullRefreshing(false);
    }
  }, [refresh, isCurrentView]);

  const retry = useCallback(() => {
    if (isCurrentView()) void refresh({ force: true });
  }, [refresh, isCurrentView]);
  // The API back after an outage: the list read again, unless a read landed since the connection
  // was lost, or it is within its stale window.
  useReconnectRefresh(() => void refresh(), { onScreen: isCurrentView, readAt: readTodosAt });

  const listHeader = useMemo(
    () => (
      <TodosListHeader
        error={Boolean(error)} stale={loaded}
        onRetry={retry}
        showEmpty={showTodosEmptyHero}
        allDone={allDone}
      />
    ),
    [error, loaded, retry, showTodosEmptyHero, allDone],
  );

  // `now` moves on as reminders fall due, so a to-do moves to Overdue while the list is open.
  // When a ticked to-do's moment ends, the rows slide to their new places instead of jumping.
  const slideNextChange = useRef<(() => void) | null>(null);
  const slideRows = useCallback(() => slideNextChange.current?.(), []);
  useEffect(() => {
    editingIdRef.current = actions.editingTodo?.id ?? null;
  }, [actions.editingTodo]);
  const { lingering, onToggle: tickInPlace } = useLingeringTicks(actions.handleToggle, slideRows);
  const rows = useMemo(() => buildTodoListRows(todos, now, lingering), [todos, now, lingering]);
  const selected = useMemo(() => new Set(selectedIds), [selectedIds]);
  // Every row takes these: a new function each render redrew every row on any change (a toggle).
  const openTodoEditor = actions.openTodoEditor;
  const openTodo = useCallback((todo: Parameters<typeof openTodoEditor>[0]) => {
    if (!isCurrentView()) return;
    setMenuOpen(false);
    setDetailMenu(false);
    setEditorOpen(false);
    openTodoEditor(todo);
  }, [isCurrentView, openTodoEditor]);
  const toggleSelected = useCallback((todo: { id: string }) => {
    setSelectedIds((current) =>
      current.includes(todo.id) ? current.filter((id) => id !== todo.id) : [...current, todo.id],
    );
  }, []);
  if (!token) return null;

  if (loading && todos.length === 0) {
    return <SkeletonList />;
  }

  const openEditor = () => {
    if (!isCurrentView()) return;
    setMenuOpen(false);
    setDetailMenu(false);
    actions.startNewTodo();
    setEditorOpen(true);
  };

  const deleteSelected = () => {
    if (selectedIds.length === 0) return;
    void confirmDialog({
      title: t("todos.delete_selected", { count: selectedIds.length }), message: t("todos.delete_selected_body"),
      cancelLabel: t("common.cancel"),
      confirmLabel: t("common.delete"),
      destructive: true,
    }).then((ok) => {
      if (!ok) return;
      void actions.handleDeleteMany(selectedIds);
      leaveSelection();
    });
  };

  return (
    // The root layout already provides GestureHandlerRootView — a nested one
    // here steals gesture routing (see lessons: drawer pan vs mic press).
    <View style={s.root}>
      {/* What the new to-do sheet covers (sheets and menus sit beside it); empty while a to-do's page is open. */}
      <SheetCover covered={editorOpen} style={detailOpen ? null : s.root}>
        {detailOpen ? null : (
        <TodosScrollList
          rows={rows}
          now={now}
          error={Boolean(error)}
          listHeader={listHeader}
          refreshing={pullRefreshing}
          onRefresh={onPullRefresh}
          highlight={highlightId}
          busyTodoIds={actions.busyTodoIds}
          onToggle={tickInPlace}
          slideRowsRef={slideNextChange}
          onToggleSubtask={actions.handleToggleSubtask}
          onOpen={openTodo}
          onDeleteItem={actions.handleDeleteItem}
          selecting={selecting}
          selectedIds={selected}
          onSelect={toggleSelected}
          onShowOlder={olderCompleted && !selecting ? () => void showOlderCompleted() : undefined}
          completedOpen={completedOpen}
          onToggleCompleted={toggleCompleted}
          revealId={revealId}
          onRevealed={revealed}
        />
        )}

        {selecting && !detailOpen ? (
          <TodoSelectionBar
            count={selectedIds.length}
            onComplete={() => {
              void actions.handleMarkDone(selectedIds);
              leaveSelection();
            }}
            onDelete={deleteSelected}
          />
        ) : detailOpen ? null : (
          <AddFab
            wave
            onPress={openEditor}
            accessibilityLabel={t("todos.add_todo")}
          />
        )}
      </SheetCover>

      <TodosListMenu
        visible={menuOpen && !selecting && !detailOpen}
        anchorRef={menuAnchorRef}
        onSelect={() => {
          setSelectedIds([]);
          setSelecting(true);
        }}
        hasDone={olderCompleted || todos.some((todo) => todo.checked)}
        onClearDone={() => void actions.handleClearDone()}
        onClose={() => setMenuOpen(false)}
      />

      <TodoQuickAdd
        visible={editorOpen}
        saving={actions.savingTodo}
        todos={todos}
        onClose={() => { if (isCurrentView()) setEditorOpen(false); }}
        onSave={(content, due, recurrence, topic, subtasks) =>
          void actions.handleCreateTodo(
            content,
            due,
            (created) => {
              setEditorOpen(false);
              if (!isCurrentView()) return;
              // In its section wherever it falls, scrolled on screen: a later day or Anytime may
              // be far down the list.
              reveal(created);
            },
            recurrence,
            topic,
            subtasks,
          )
        }
      />

      <TodoDetail
        actions={actions}
        todos={todos}
        getTodos={getTodos}
        editRef={editRef}
        editingIdRef={editingIdRef}
        menuAnchorRef={menuAnchorRef}
        menuOpen={detailMenu}
        closeMenu={() => setDetailMenu(false)}
        leadMinutes={user?.reminder_lead_minutes}
        onChangeLead={(minutes) => updateUser({ reminder_lead_minutes: minutes })}
      />
    </View>
  );
}

/** A to-do's page and the menu its header's ⋮ drops: Mark done and Delete. */
function TodoDetail({
  actions, todos, getTodos, editRef, editingIdRef, menuAnchorRef, menuOpen, closeMenu, leadMinutes, onChangeLead,
}: {
  actions: ReturnType<typeof useTodosActions>;
  todos: Todo[];
  getTodos: () => Todo[];
  editRef: RefObject<TodoEditorHandle | null>;
  editingIdRef: RefObject<string | null>;
  menuAnchorRef: RefObject<HostInstance | null>;
  menuOpen: boolean;
  closeMenu: () => void;
  leadMinutes: ComponentProps<typeof TodoEditorSheet>["leadMinutes"];
  onChangeLead: ComponentProps<typeof TodoEditorSheet>["onChangeLead"];
}) {
  return (
    <>
      <TodoEditorSheet
        ref={editRef}
        visible={actions.editingTodo != null}
        editTodo={actions.editingTodo}
        savedTodo={todos.find((todo) => todo.id === actions.editingTodo?.id) ?? null}
        readOnly={todos.find((todo) => todo.id === actions.editingTodo?.id)?.checked ?? actions.editingTodo?.checked ?? false}
        saving={
          actions.editingTodo
            ? actions.busyTodoIds.has(actions.editingTodo.id)
            : false
        }
        todos={todos}
        leadMinutes={leadMinutes}
        onChangeLead={onChangeLead}
        onClose={actions.closeTodoEditor}
        onToggleSubtask={(subtaskId) => {
          const target = actions.editingTodo;
          if (target) actions.handleToggleSubtask(target, subtaskId);
        }}
        onSave={(content, due, recurrence, topic, subtasks) => {
          const target = actions.editingTodo;
          if (target) void actions.handleUpdateTodo(target, content, due, recurrence, topic, true, subtasks);
        }}
      />

      <TodoDetailMenu
        visible={menuOpen && actions.editingTodo != null}
        anchorRef={menuAnchorRef}
        checked={todos.find((todo) => todo.id === actions.editingTodo?.id)?.checked ?? actions.editingTodo?.checked ?? false}
        onMarkDone={() => {
          const current = todos.find((todo) => todo.id === actions.editingTodo?.id) ?? actions.editingTodo;
          closeMenu();
          if (!current) return;
          const draft = editRef.current?.pending() ?? null;
          void (async () => {
            if (draft) {
              const saved = await actions.handleUpdateTodo(
                current,
                draft.content,
                draft.due,
                draft.recurrence,
                draft.topic,
                false,
                draft.subtasks,
              );
              if (!saved) return;
            }
            await actions.handleToggle(current);
            // The page reads the to-do again as it now is: a repeating one has moved to its next
            // date with its checklist unticked, and the page's old date and ticks, saved on
            // leaving, would have put it back on the occurrence just done.
            const fresh = getTodos().find((todo) => todo.id === current.id);
            if (fresh && editingIdRef.current === current.id) actions.openTodoEditor(fresh);
          })();
        }}
        onDelete={() => {
          const current = todos.find((todo) => todo.id === actions.editingTodo?.id) ?? actions.editingTodo;
          closeMenu();
          if (current) actions.handleDeleteItem(current);
        }}
        onClose={closeMenu}
      />
    </>
  );
}

/** Its route's error view: a crash here leaves the rest of the app working. */
export { ScreenErrorBoundary as ErrorBoundary } from "@/components/ScreenErrorBoundary";
