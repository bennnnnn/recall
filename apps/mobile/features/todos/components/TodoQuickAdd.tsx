import { useEffect, useMemo, useRef, useState } from "react";
import { BackHandler, Keyboard, Pressable, ScrollView, StyleSheet, Text, TextInput, View, type ScrollViewInstance } from "react-native";
import { useTranslation } from "react-i18next";

import { TodoCategoryPicker } from "@/features/todos/components/TodoCategoryField";
import { TodoSubtaskList } from "@/features/todos/components/TodoSubtaskList";
import { TodoWhenDialog } from "@/features/todos/components/TodoWhenDialog";
import type { TodoDue } from "@/features/todos/model/dueDate";
import { emptySubtaskDraft, MAX_SUBTASKS, type SubtaskDraft } from "@/features/todos/model/subtasks";
import { categoryText } from "@/features/todos/model/todoCategories";
import { DEFAULT_TOPIC } from "@/features/todos/model/todoTopics";
import { whenLabel } from "@/features/todos/model/whenLabel";
import type { RecurrenceRule, Todo } from "@/lib/api";
import { tap } from "@/lib/haptics";
import { Radius } from "@/lib/radius";
import { Space } from "@/lib/space";
import { type Theme, useTheme } from "@/lib/theme";
import { Type, Weight } from "@/lib/type";
import { Chip } from "@/ui/controls/Chip";
import { IconButton } from "@/ui/controls/IconButton";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";
import { Sheet } from "@/ui/overlay/Sheet";

/** About four sub-task lines; more scroll inside it. */
const SUBTASK_WINDOW = 4 * 46;

type Props = {
  visible: boolean;
  saving: boolean;
  todos: Todo[];
  onClose: () => void;
  onSave: (
    content: string,
    due: TodoDue | null,
    recurrence: RecurrenceRule | null,
    topic: string,
    subtasks: SubtaskDraft[],
  ) => void;
};

/**
 * The date button's icon: a calendar with today's day of the month in it, as a phone's
 * calendar app shows it. Lit (the button's colour) when the to-do has a date.
 */
function CalendarDayIcon({ day, color }: { day: number; color: string }) {
  return (
    <View style={calendarStyles.wrap} accessible={false} importantForAccessibility="no-hide-descendants">
      <Icon name="calendar" size={CALENDAR_ICON} color={color} />
      <View style={calendarStyles.dayBox} pointerEvents="none">
        <Text style={[calendarStyles.day, { color }]} allowFontScaling={false} testID="todo-quick-add-day">
          {day}
        </Text>
      </View>
    </View>
  );
}


/**
 * A new to-do, written on the keyboard: its words, an optional checklist under them, and a
 * row of chips for what is optional (category, date, time, repeat). Send, or the keyboard's
 * Return in the words, saves it. Editing a saved to-do keeps its own page.
 */
export function TodoQuickAdd({ visible, saving, todos, onClose, onSave }: Props) {
  const { t } = useTranslation();
  const C = useTheme();
  const s = useMemo(() => makeStyles(C), [C]);
  const [text, setText] = useState("");
  const [due, setDue] = useState<TodoDue | null>(null);
  const [repeat, setRepeat] = useState<RecurrenceRule | null>(null);
  const [topic, setTopic] = useState(DEFAULT_TOPIC);
  const [subtasks, setSubtasks] = useState<SubtaskDraft[]>([]);
  const [focusKey, setFocusKey] = useState<string | null>(null);
  const [picker, setPicker] = useState(false);
  const [whenOpen, setWhenOpen] = useState(false);
  const subtaskScroll = useRef<ScrollViewInstance>(null);

  // Each opening starts blank.
  useEffect(() => {
    if (!visible) {
      setPicker(false);
      return;
    }
    setText("");
    setDue(null);
    setRepeat(null);
    setTopic(DEFAULT_TOPIC);
    setSubtasks([]);
    setFocusKey(null);
    setWhenOpen(false);
  }, [visible]);

  const canSave = text.trim().length > 0 && !saving;
  const save = () => {
    if (!canSave) return;
    tap();
    onSave(text, due, repeat, topic, subtasks);
  };
  const open = () => {
    Keyboard.dismiss();
    setPicker(true);
  };
  const close = () => {
    if (saving) return;
    if (picker) setPicker(false);
    else onClose();
  };

  useEffect(() => {
    if (!visible) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      close();
      return true;
    });
    return () => sub.remove();
  });

  const addSubtask = () => {
    if (subtasks.length >= MAX_SUBTASKS) return;
    const line = emptySubtaskDraft();
    setSubtasks([...subtasks, line]);
    setFocusKey(line.key);
  };

  const category = categoryText(topic, t);
  const whenSpoken = whenLabel(due, repeat, t);
  return (
    <>
      <Sheet
        embedded
        visible={visible}
        onClose={close}
        variant="bottom"
        keyboardAvoiding
        withHandle={false}
        contentContainerStyle={s.sheet}
      >
        <View style={s.field}>
          <TextInput
            style={s.input}
            placeholder={t("todos.todo_placeholder")}
            placeholderTextColor={C.textTertiary}
            value={text}
            onChangeText={setText}
            autoFocus
            multiline
            submitBehavior="submit"
            returnKeyType="done"
            onSubmitEditing={save}
            maxLength={500}
            editable={!saving}
            accessibilityLabel={t("todos.todo_label")}
            underlineColorAndroid="transparent"
            testID="todo-quick-add-input"
          />
        </View>
        {subtasks.length ? (
          // A short window under the words: a long checklist scrolls in it, and the words and
          // the buttons stay where they are.
          <ScrollView
            ref={subtaskScroll}
            style={s.subtasks}
            keyboardShouldPersistTaps="handled"
            onContentSizeChange={() => subtaskScroll.current?.scrollToEnd({ animated: true })}
            testID="todo-quick-add-subtasks"
          >
            <TodoSubtaskList items={subtasks} onChange={setSubtasks} focusKey={focusKey} />
          </ScrollView>
        ) : null}
        <View style={s.bar}>
          <Chip
            accessibilityRole="button"
            icon="folder"
            label={category ?? t("todos.category_label")}
            selected={Boolean(category)}
            onPress={() => open()}
          />
          {/* The date is an icon, lit when one is set: the chip's words took the row's room. */}
          <IconButton
            icon={<CalendarDayIcon day={new Date().getDate()} color={due ? C.primary : C.textSecondary} />}
            style={[s.tool, due && s.toolOn]}
            accessibilityLabel={whenSpoken ? `${t("todos.date_label")}, ${whenSpoken}` : t("todos.date_label")}
            onPress={() => {
              Keyboard.dismiss();
              setWhenOpen(true);
            }}
            testID="todo-quick-add-when"
          />
          <IconButton
            name="list"
            color={subtasks.length ? C.primary : C.textSecondary}
            style={[s.tool, subtasks.length > 0 && s.toolOn]}
            disabled={subtasks.length >= MAX_SUBTASKS}
            accessibilityLabel={t("todos.subtask_add")}
            onPress={addSubtask}
            testID="todo-quick-add-subtask"
          />
          <Pressable
            style={[s.send, !canSave && s.sendOff]}
            disabled={!canSave}
            onPress={save}
            accessibilityRole="button"
            accessibilityLabel={t("common.save")}
            accessibilityState={{ disabled: !canSave }}
            testID="todo-quick-add-send"
          >
            {/* A tick: it adds a to-do, not sends a message. */}
            <Icon name="check" size={IconSize.sm} color={C.onPrimary} />
          </Pressable>
        </View>
      </Sheet>
      {visible && picker ? (
        <TodoCategoryPicker
          topic={topic}
          todos={todos}
          disabled={saving}
          onChange={setTopic}
          onClose={() => setPicker(false)}
        />
      ) : null}
      <TodoWhenDialog
        visible={visible && whenOpen}
        due={due}
        repeat={repeat}
        onConfirm={(nextDue, nextRepeat) => {
          setDue(nextDue);
          setRepeat(nextDue ? nextRepeat : null);
        }}
        onClose={() => setWhenOpen(false)}
      />
    </>
  );
}

const CALENDAR_ICON = 24;
const calendarStyles = StyleSheet.create({
  wrap: { width: CALENDAR_ICON, height: CALENDAR_ICON },
  // The calendar's page under its top bar (the glyph's rows 10 to 22 of 24).
  dayBox: {
    position: "absolute",
    left: 0,
    right: 0,
    top: CALENDAR_ICON * 0.4,
    height: CALENDAR_ICON * 0.52,
    alignItems: "center",
    justifyContent: "center",
  },
  day: { ...Type.micro, ...Weight.bold, lineHeight: 12 },
});

function makeStyles(C: Theme) {
  return StyleSheet.create({
    sheet: {
      backgroundColor: C.surface,
      borderTopLeftRadius: Radius.sheet,
      borderTopRightRadius: Radius.sheet,
      paddingHorizontal: Space.md,
      // The sheet's own drag strip is the room above the words; the sheet adds the bottom's.
      paddingTop: 0,
      gap: Space.sm,
    },
    field: {
      backgroundColor: C.bg,
      borderRadius: Radius.lg,
      paddingHorizontal: Space.md,
      paddingVertical: Space.sm,
    },
    input: { ...Type.body, color: C.text, minHeight: Space.minTouch, maxHeight: 160, textAlignVertical: "top" },
    subtasks: { paddingHorizontal: Space.sm, flexGrow: 0, maxHeight: SUBTASK_WINDOW },
    // One row, no scrolling, set a little apart from the words above it: category, date,
    // sub-task and save spread evenly across it.
    bar: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginTop: Space.xs },
    tool: { borderRadius: Radius.full },
    toolOn: { backgroundColor: C.primaryLight },
    send: {
      width: 44,
      height: 44,
      borderRadius: Radius.full,
      backgroundColor: C.primary,
      alignItems: "center",
      justifyContent: "center",
    },
    sendOff: { opacity: 0.4 },
  });
}
