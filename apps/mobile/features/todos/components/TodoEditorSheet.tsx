import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useState } from "react";
import { BackHandler, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { useTranslation } from "react-i18next";

import { TodoCategoryField , TodoCategoryPicker } from "@/features/todos/components/TodoCategoryField";
import { makeTodosStyles } from "@/features/todos/components/todosStyles";
import { TodoDateFields } from "@/features/todos/components/TodoDateFields";
import { TodoSubtaskList } from "@/features/todos/components/TodoSubtaskList";
import { useRemindAt } from "@/features/todos/hooks/useRemindAt";
import { dueOfTodo, sameDue, type TodoDue } from "@/features/todos/model/dueDate";
import {
  draftsOf,
  emptySubtaskDraft,
  MAX_SUBTASKS,
  sameSubtasks,
  type SubtaskDraft,
} from "@/features/todos/model/subtasks";
import { DEFAULT_TOPIC } from "@/features/todos/model/todoTopics";
import type { RecurrenceRule, Todo } from "@/lib/api";
import { selection } from "@/lib/haptics";
import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

type TodoEditorDraft = {
  content: string;
  /** The date, and its time when it has one. */
  due: TodoDue | null;
  recurrence: RecurrenceRule | null;
  topic: string;
  subtasks: SubtaskDraft[];
};

export type TodoEditorHandle = {
  leave: () => void;
  /** Unsaved detail edits. Null when the form matches the saved to-do. */
  pending: () => TodoEditorDraft | null;
};

/**
 * A saved to-do's own page, under the navigation header: its category, words, checklist,
 * date, time, repeat and Remind at. Edits save on leaving. A new to-do is written in
 * `TodoQuickAdd` instead.
 */
export const TodoEditorSheet = forwardRef<
  TodoEditorHandle,
  {
    visible: boolean;
    saving: boolean;
    todos: Todo[];
    /** The profile's reminder lead, which Remind at on the detail page sets. */
    leadMinutes?: number;
    onChangeLead?: (minutes: number) => Promise<void>;
    /** The to-do the page edits, including its optional date. */
    editTodo?: Todo | null;
    /** `editTodo` as the list holds it now: its notify_at moves with the lead time,
     * quiet hours and zone while the page is open. */
    savedTodo?: Todo | null;
    /** Completed to-dos can be viewed, unmarked, or deleted. Fields stay fixed. */
    readOnly?: boolean;
    /** Ticks a saved sub-task at once, as the list does; a line not saved yet waits for leaving. */
    onToggleSubtask?: (subtaskId: string) => void;
    onClose: () => void;
    onSave: (
      content: string,
      due: TodoDue | null,
      recurrence: RecurrenceRule | null,
      topic: string,
      subtasks: SubtaskDraft[],
    ) => void;
  }
>(function TodoEditorSheet({
  visible,
  saving,
  todos,
  leadMinutes,
  onChangeLead,
  editTodo,
  savedTodo,
  readOnly = false,
  onToggleSubtask,
  onClose,
  onSave,
}, ref) {
  const { t } = useTranslation();
  const C = useTheme();
  const s = useMemo(() => makeTodosStyles(C), [C]);
  const [text, setText] = useState("");
  const [due, setDue] = useState<TodoDue | null>(null);
  const [repeat, setRepeat] = useState<RecurrenceRule | null>(null);
  const [topic, setTopic] = useState(DEFAULT_TOPIC);
  const [subtasks, setSubtasks] = useState<SubtaskDraft[]>([]);
  const [focusKey, setFocusKey] = useState<string | null>(null);
  const [picker, setPicker] = useState(false);

  useEffect(() => {
    if (!visible) {
      setPicker(false);
      return;
    }
    setText(editTodo?.content ?? "");
    setDue(editTodo ? dueOfTodo(editTodo) : null);
    setRepeat(editTodo?.recurrence_rule ?? null);
    setTopic(editTodo?.topic?.trim() || DEFAULT_TOPIC);
    setSubtasks(draftsOf(editTodo));
    setFocusKey(null);
    setPicker(false);
  }, [visible, editTodo]);

  // Remind at: the server's instant for the time and repeat on screen; a date alone has none.
  const remindAt = useRemindAt({ dueDate: due?.hasTime ? due.date : null, repeat, saved: savedTodo ?? editTodo, enabled: visible });

  const closePicker = () => setPicker(false);

  const dirty =
    text !== (editTodo?.content ?? "") ||
    !sameDue(due, editTodo ? dueOfTodo(editTodo) : null) ||
    repeat !== (editTodo?.recurrence_rule ?? null) ||
    topic !== (editTodo?.topic?.trim() || DEFAULT_TOPIC) ||
    // Against the list's row: a tick saved at once is in it, so it leaves nothing to save.
    !sameSubtasks(subtasks, (savedTodo ?? editTodo)?.subtasks);

  const leave = useCallback(() => {
    if (saving) return;
    if (picker) {
      setPicker(false);
      return;
    }
    if (readOnly || !dirty || text.trim().length === 0) {
      onClose();
      return;
    }
    onSave(text, due, repeat, topic, subtasks);
  }, [saving, picker, readOnly, dirty, text, due, repeat, topic, subtasks, onClose, onSave]);

  const pending = useCallback((): TodoEditorDraft | null => {
    if (readOnly || !dirty || text.trim().length === 0) return null;
    return { content: text, due, recurrence: repeat, topic, subtasks };
  }, [readOnly, dirty, text, due, repeat, topic, subtasks]);

  useImperativeHandle(ref, () => ({ leave, pending }), [leave, pending]);

  useEffect(() => {
    if (!visible) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      leave();
      return true;
    });
    return () => sub.remove();
  }, [visible, leave]);

  const addSubtask = () => {
    if (subtasks.length >= MAX_SUBTASKS) return;
    selection();
    const line = emptySubtaskDraft();
    setSubtasks([...subtasks, line]);
    setFocusKey(line.key);
  };

  if (!visible) return null;
  return (
    <View style={s.detailPage}>
      <ScrollView
        style={s.detailPage}
        contentContainerStyle={s.sheetBody}
        keyboardShouldPersistTaps="handled"
      >
        <TodoCategoryField
          topic={topic}
          disabled={saving || readOnly}
          onOpen={() => setPicker(true)}
        />
        {readOnly ? (
          <Text style={s.reviewTitle}>{text}</Text>
        ) : (
          <TextInput
            style={s.reviewTitle}
            placeholder={t("todos.todo_placeholder")}
            placeholderTextColor={C.textTertiary}
            value={text}
            onChangeText={setText}
            returnKeyType="done"
            multiline
            scrollEnabled={false}
            maxLength={500}
            editable={!saving}
            underlineColorAndroid="transparent"
          />
        )}
        {subtasks.length || !readOnly ? (
          <View style={styles.subtasks}>
            <TodoSubtaskList
              items={subtasks}
              onChange={setSubtasks}
              editable={!readOnly && !saving}
              tickable
              focusKey={focusKey}
              onTick={(item) => {
                setSubtasks((lines) => lines.map((line) => (line.key === item.key ? { ...line, checked: !line.checked } : line)));
                if (item.id) onToggleSubtask?.(item.id);
              }}
            />
            {!readOnly && subtasks.length < MAX_SUBTASKS ? (
              <Pressable
                style={styles.addLine}
                onPress={addSubtask}
                disabled={saving}
                accessibilityRole="button"
                testID="todo-add-subtask"
              >
                <Icon name="plus" size={IconSize.sm} color={C.primary} />
                <Text style={[styles.addText, { color: C.primary }]}>{t("todos.subtask_add")}</Text>
              </Pressable>
            ) : null}
          </View>
        ) : null}
        <TodoDateFields
          key={editTodo?.id ?? "new"}
          due={due}
          onDueChange={setDue}
          repeat={repeat}
          onRepeatChange={setRepeat}
          todos={todos}
          excludeId={editTodo?.id}
          remindAt={remindAt}
          disabled={saving || readOnly}
          leadMinutes={leadMinutes}
          onChangeLead={readOnly ? undefined : onChangeLead}
        />
      </ScrollView>
      {!readOnly && picker ? (
        <TodoCategoryPicker
          topic={topic}
          todos={todos}
          disabled={saving}
          onChange={setTopic}
          onClose={closePicker}
        />
      ) : null}
    </View>
  );
});

const styles = StyleSheet.create({
  subtasks: { gap: Space.xxs, paddingVertical: Space.xs },
  addLine: { flexDirection: "row", alignItems: "center", gap: Space.sm, minHeight: Space.minTouch },
  addText: { ...Type.body },
});
