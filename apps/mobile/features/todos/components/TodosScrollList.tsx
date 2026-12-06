import { useEffect, useMemo, useRef, type ReactElement, type RefObject } from "react";
import { LayoutAnimation, RefreshControl, Text, View } from "react-native";
import { FlashList, type FlashListRef } from "@shopify/flash-list";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useTranslation } from "react-i18next";

import { TodoRow } from "@/features/todos/components/TodoRow";
import { TodoSectionHeading } from "@/features/todos/components/TodoSectionHeading";
import { makeTodosStyles } from "@/features/todos/components/todosStyles";
import type { Todo } from "@/lib/api";
import { formatDate } from "@/lib/datetime/format";
import { clashClusters, groupBySameTime, type ClashCluster } from "@/features/todos/model/reminderOverlap";
import { overdueAt } from "@/features/todos/model/dueDate";
import {
  doneDay,
  todoListRowKey,
  type DoneDay,
  type TodoListRow,
  type TodoSection,
} from "@/features/todos/model/todoListRows";
import { useReduceMotion } from "@/lib/theme/reduceMotion";
import { useTheme } from "@/lib/theme/colors";
import { addFabClearance } from "@/ui/controls/addFabLayout";
import { Button } from "@/ui/controls/Button";
import type { Translate } from "@/lib/i18n/translate";

type Props = {
  rows: TodoListRow[];
  /** The to-do clock (useReminderClock): a time it has passed reads as overdue, a date alone
   * once its day has ended. */
  now: Date;
  error: boolean;
  listHeader: ReactElement;
  refreshing?: boolean;
  onRefresh?: () => void;
  highlight?: string;
  busyTodoIds: ReadonlySet<string>;
  onToggle: (todo: Todo) => void;
  /** Ticks one sub-task of an open to-do, shown under it. */
  onToggleSubtask?: (todo: Todo, subtaskId: string) => void;
  onOpen: (todo: Todo) => void;
  onDeleteItem: (todo: Todo) => void;
  selecting?: boolean;
  selectedIds?: ReadonlySet<string>;
  onSelect?: (todo: Todo) => void;
  /** Completed to-dos from before the last 30 days were left out: read them. Offered at the
   * end of the opened Completed section, which shows even with no recent ones for it. */
  onShowOlder?: () => void;
  /** Completed is open: its to-dos under its heading. It starts folded. */
  completedOpen: boolean;
  onToggleCompleted: () => void;
  /** Filled with what readies the next change of rows to slide (a ticked to-do going down to
   * Completed): FlashList stops recycling for it, and LayoutAnimation eases the rows. */
  slideRowsRef?: RefObject<(() => void) | null>;
  /** A to-do to scroll on screen once its row is in the list (a new one, or one opened from
   * Home or a push); `onRevealed` once it has. */
  revealId?: string | null;
  onRevealed?: () => void;
};

type CardProps = Pick<Props, "now" | "highlight" | "busyTodoIds" | "onToggle" | "onToggleSubtask" | "onOpen" | "onDeleteItem"
  | "selecting" | "selectedIds" | "onSelect"> & { section: TodoSection; todos: Todo[] };

/**
 * One list cell: a section's heading, or one card of to-dos due at the same time. A
 * cell per card, not per day, so FlashList mounts only the cards on screen: a day
 * of 300 to-dos used to be one cell that mounted all 300 rows.
 */
type TodoListItem =
  | { kind: "heading"; key: string; section: TodoSection; dayKey?: string; count: number }
  | { kind: "card"; key: string; section: TodoSection; todos: Todo[] };

/** How long a row takes to slide into its new place. */
const SLIDE_MS = 280;

const COMPLETED_KEY = todoListRowKey({ kind: "heading", section: "completed", key: "completed", count: 0 });

const DONE_DAYS: DoneDay[] = ["done_today", "done_yesterday", "done_earlier"];

/** Completed's open cards, under the day each was done: Today, Yesterday, Earlier. */
function doneItems(todos: Todo[], now: Date): TodoListItem[] {
  const byDay = new Map<DoneDay, Todo[]>();
  for (const todo of todos) {
    const day = doneDay(todo.updated_at, now);
    const group = byDay.get(day);
    if (group) group.push(todo);
    else byDay.set(day, [todo]);
  }
  const items: TodoListItem[] = [];
  for (const day of DONE_DAYS) {
    const group = byDay.get(day);
    if (!group) continue;
    items.push({ kind: "heading", key: `heading-${day}`, section: day, count: group.length });
    for (const todo of group) {
      items.push({ kind: "card", key: todoListRowKey({ kind: "todo", todo }), section: day, todos: [todo] });
    }
  }
  return items;
}

/** The cells, Completed's cards only while it is open; `olderHidden` heads Completed even with none recent. */
function itemsFromRows(rows: TodoListRow[], completedOpen: boolean, olderHidden: boolean, now: Date): TodoListItem[] {
  const items: TodoListItem[] = [];
  let heading: Extract<TodoListRow, { kind: "heading" }> | null = null;
  let todos: Todo[] = [];
  const flush = () => {
    if (heading && todos.length) {
      const { section, dayKey } = heading;
      items.push({ kind: "heading", key: todoListRowKey(heading), section, dayKey, count: todos.length });
      if (section === "completed") {
        if (completedOpen) items.push(...doneItems(todos, now));
      } else {
        for (const group of groupBySameTime(todos)) {
          items.push({ kind: "card", key: todoListRowKey({ kind: "todo", todo: group[0]! }), section, todos: group });
        }
      }
    }
    todos = [];
  };
  for (const row of rows) {
    if (row.kind === "heading") {
      flush();
      heading = row;
      continue;
    }
    if (heading) todos.push(row.todo);
  }
  flush();
  if (olderHidden && !items.some((item) => item.key === COMPLETED_KEY)) {
    items.push({ kind: "heading", key: COMPLETED_KEY, section: "completed", count: 0 });
  }
  return items;
}

/** Scroll `revealId`'s card to the middle of the list once it is drawn, as a chat's highlighted message is. */
function useRevealTodo(
  listRef: RefObject<FlashListRef<TodoListItem> | null>,
  items: TodoListItem[],
  revealId: string | null | undefined,
  onRevealed: (() => void) | undefined,
): void {
  useEffect(() => {
    if (!revealId) return;
    const index = items.findIndex((item) => item.kind === "card" && item.todos.some((todo) => todo.id === revealId));
    if (index < 0) return;
    // A frame later: the list lays out a row it has just been given before it can scroll to it.
    const frame = requestAnimationFrame(() => {
      void listRef.current?.scrollToIndex({ index, animated: true, viewPosition: 0.5 });
      onRevealed?.();
    });
    return () => cancelAnimationFrame(frame);
  }, [listRef, items, revealId, onRevealed]);
}

function joinNames(names: string[], locale: string): string {
  try {
    return new Intl.ListFormat(locale, { type: "conjunction", style: "long" }).format(names);
  } catch {
    return names.join(", ");
  }
}

function clashLines(clusters: ClashCluster[], locale: string, t: Translate): string[] {
  return clusters.map((cluster) => {
    const time = formatDate(new Date(cluster.at), "time");
    if (cluster.names.length === 2) {
      return t("todos.day_clash_pair", {
        first: cluster.names[0] ?? "",
        second: cluster.names[1] ?? "",
        time,
      });
    }
    return t("todos.day_clash_many", { names: joinNames(cluster.names, locale), time });
  });
}

/** One card of to-dos due at the same time, under the line that names any clash. */
function TodoCard({ section, todos, now, highlight, busyTodoIds, onToggle, onToggleSubtask, onOpen, onDeleteItem, selecting = false,
  selectedIds, onSelect }: CardProps) {
  const { t, i18n } = useTranslation();
  const C = useTheme();
  const s = useMemo(() => makeTodosStyles(C), [C]);
  const lines = clashLines(clashClusters(todos), i18n.language, t);
  return (
    <View>
      <View style={s.daySheet}>
        {lines.length ? (
          <View style={s.dayClash}>
            {lines.map((line) => (
              <Text key={line} style={s.dayClashText}>
                {line}
              </Text>
            ))}
          </View>
        ) : null}
        {todos.map((todo, todoIndex) => (
          <View key={todoListRowKey({ kind: "todo", todo })}>
            {todoIndex > 0 ? <View style={s.sheetRule} /> : null}
            <TodoRow
              todo={todo}
              section={section}
              pastDue={(overdueAt(todo) ?? Infinity) < now.getTime()}
              highlighted={highlight === todo.id}
              busy={busyTodoIds.has(todo.id)}
              onToggle={onToggle}
              onToggleSubtask={onToggleSubtask}
              onOpen={onOpen}
              onDelete={onDeleteItem}
              selecting={selecting}
              selected={selectedIds?.has(todo.id) ?? false}
              onSelect={onSelect}
            />
          </View>
        ))}
      </View>
    </View>
  );
}

/**
 * Virtualized To-do list, one list of sections: Overdue, Today, Tomorrow, each later day,
 * Anytime, then Completed folded under its count. Each heading, then its cards of same-time
 * to-dos.
 */
export function TodosScrollList({
  rows,
  now,
  error,
  listHeader,
  refreshing = false,
  onRefresh,
  highlight,
  busyTodoIds,
  onToggle,
  onToggleSubtask,
  onOpen,
  onDeleteItem,
  selecting = false,
  selectedIds,
  onSelect,
  onShowOlder,
  completedOpen,
  onToggleCompleted,
  revealId,
  onRevealed,
  slideRowsRef,
}: Props) {
  const { t } = useTranslation();
  const C = useTheme();
  const s = useMemo(() => makeTodosStyles(C), [C]);
  const olderHidden = Boolean(onShowOlder);
  const items = useMemo(
    () => itemsFromRows(rows, completedOpen, olderHidden, now),
    [rows, completedOpen, olderHidden, now],
  );
  const listRef = useRef<FlashListRef<TodoListItem>>(null);
  useRevealTodo(listRef, items, revealId, onRevealed);
  const reduceMotion = useReduceMotion();
  useEffect(() => {
    if (!slideRowsRef) return;
    slideRowsRef.current = () => {
      if (reduceMotion) return;
      listRef.current?.prepareForLayoutAnimationRender();
      LayoutAnimation.configureNext(LayoutAnimation.create(SLIDE_MS, "easeInEaseOut", "opacity"));
    };
    return () => { slideRowsRef.current = null; };
  }, [slideRowsRef, reduceMotion]);
  // The last row scrolls clear of the bottom-right add FAB.
  const insets = useSafeAreaInsets();
  const card = { now, highlight, busyTodoIds, onToggle, onToggleSubtask, onOpen, onDeleteItem, selecting, selectedIds, onSelect };

  return (
    <FlashList
      ref={listRef}
      data={items}
      keyExtractor={(item) => item.key}
      getItemType={(item) => item.kind}
      style={s.list}
      contentContainerStyle={[
        items.length === 0 && !error ? s.listEmpty : undefined,
        s.listContent,
        { paddingBottom: addFabClearance(insets.bottom) },
      ]}
      extraData={selecting ? [...(selectedIds ?? [])].join(",") : highlight ?? "browse"}
      keyboardShouldPersistTaps="handled"
      refreshControl={
        onRefresh ? (
          <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={C.primary} />
        ) : undefined
      }
      ListHeaderComponent={listHeader}
      ListFooterComponent={
        // Completed is the last section: its end is the list's.
        onShowOlder && completedOpen ? (
          <View style={s.olderFooter}>
            <Button variant="ghost" size="sm" title={t("todos.show_older_completed")} onPress={onShowOlder} />
          </View>
        ) : null
      }
      renderItem={({ item, index }) => item.kind === "heading" ? (
        <TodoSectionHeading section={item.section} dayKey={item.dayKey} count={item.count} first={index === 0}
          completedOpen={completedOpen} onToggleCompleted={onToggleCompleted} />
      ) : (
        <TodoCard {...card} section={item.section} todos={item.todos} />
      )}
    />
  );
}
