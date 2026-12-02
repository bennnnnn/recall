import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import {
  BackHandler, Keyboard, Pressable, ScrollView, StyleSheet, Text, TextInput, View,
  type ScrollViewInstance, type StyleProp, type ViewStyle,
} from "react-native";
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
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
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
  const {
    text, setText, due, setDue, repeat, setRepeat, topic, setTopic, subtasks, setSubtasks,
    focusKey, setFocusKey, picker, setPicker, whenOpen, setWhenOpen,
  } = useQuickAddDraft(visible);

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

  useBackToClose(visible, close);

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
        <QuickAddWords styles={s} value={text} onChangeText={setText} onSubmit={save} editable={!saving} />
        {subtasks.length ? (
          <SubtaskWindow style={s.subtasks} lastKey={subtasks.at(-1)?.key}>
            <TodoSubtaskList items={subtasks} onChange={setSubtasks} focusKey={focusKey} />
          </SubtaskWindow>
        ) : null}
        <QuickAddBar
          styles={s}
          category={category}
          onCategory={open}
          dated={Boolean(due)}
          whenSpoken={whenSpoken}
          onWhen={() => {
            Keyboard.dismiss();
            setWhenOpen(true);
          }}
          subtaskCount={subtasks.length}
          onAddSubtask={addSubtask}
          canSave={canSave}
          onSave={save}
        />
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

/** What a new to-do holds while its sheet is open; each opening starts blank. */
function useQuickAddDraft(visible: boolean) {
  const [text, setText] = useState("");
  const [due, setDue] = useState<TodoDue | null>(null);
  const [repeat, setRepeat] = useState<RecurrenceRule | null>(null);
  const [topic, setTopic] = useState(DEFAULT_TOPIC);
  const [subtasks, setSubtasks] = useState<SubtaskDraft[]>([]);
  const [focusKey, setFocusKey] = useState<string | null>(null);
  const [picker, setPicker] = useState(false);
  const [whenOpen, setWhenOpen] = useState(false);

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
  return {
    text, setText, due, setDue, repeat, setRepeat, topic, setTopic, subtasks, setSubtasks,
    focusKey, setFocusKey, picker, setPicker, whenOpen, setWhenOpen,
  };
}

/** Android back while the sheet is open: `onBack`, as it is on this render. */
function useBackToClose(visible: boolean, onBack: () => void) {
  useEffect(() => {
    if (!visible) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      onBack();
      return true;
    });
    return () => sub.remove();
  });
}

/**
 * A short window under the words: a long checklist scrolls in it, and the words and the
 * buttons stay where they are. A line added at the end (the bar's button, Return on the last
 * line) scrolls into view; one added or removed in the middle leaves the window where the
 * cursor is.
 */
function SubtaskWindow({ style, lastKey, children }: {
  style: StyleProp<ViewStyle>;
  lastKey: string | undefined;
  children: ReactNode;
}) {
  const subtaskScroll = useRef<ScrollViewInstance>(null);
  const scrolledTo = useRef(lastKey);
  return (
    <ScrollView
      ref={subtaskScroll}
      style={style}
      keyboardShouldPersistTaps="handled"
      onContentSizeChange={() => {
        if (scrolledTo.current === lastKey) return;
        scrolledTo.current = lastKey;
        subtaskScroll.current?.scrollToEnd({ animated: true });
      }}
      testID="todo-quick-add-subtasks"
    >
      {children}
    </ScrollView>
  );
}

/** The to-do's words; the keyboard's Return saves it. */
function QuickAddWords({ styles: s, value, onChangeText, onSubmit, editable }: {
  styles: ReturnType<typeof makeStyles>;
  value: string;
  onChangeText: (text: string) => void;
  onSubmit: () => void;
  editable: boolean;
}) {
  const { t } = useTranslation();
  const C = useTheme();
  return (
    <View style={s.field}>
      <TextInput
        style={s.input}
        placeholder={t("todos.todo_placeholder")}
        placeholderTextColor={C.textTertiary}
        value={value}
        onChangeText={onChangeText}
        autoFocus
        multiline
        submitBehavior="submit"
        returnKeyType="done"
        onSubmitEditing={onSubmit}
        maxLength={500}
        editable={editable}
        accessibilityLabel={t("todos.todo_label")}
        underlineColorAndroid="transparent"
        testID="todo-quick-add-input"
      />
    </View>
  );
}

/** The row under the words: category, date, sub-task and save. */
function QuickAddBar({
  styles: s, category, onCategory, dated, whenSpoken, onWhen, subtaskCount, onAddSubtask, canSave, onSave,
}: {
  styles: ReturnType<typeof makeStyles>;
  category: string | null;
  onCategory: () => void;
  dated: boolean;
  whenSpoken: string | null;
  onWhen: () => void;
  subtaskCount: number;
  onAddSubtask: () => void;
  canSave: boolean;
  onSave: () => void;
}) {
  const { t } = useTranslation();
  const C = useTheme();
  return (
    <View style={s.bar}>
      <Chip
        accessibilityRole="button"
        icon="folder"
        label={category ?? t("todos.category_label")}
        selected={Boolean(category)}
        onPress={() => onCategory()}
      />
      {/* The date is an icon, lit when one is set: the chip's words took the row's room. */}
      <IconButton
        icon={<CalendarDayIcon day={new Date().getDate()} color={dated ? C.primary : C.textSecondary} />}
        style={[s.tool, dated && s.toolOn]}
        accessibilityLabel={whenSpoken ? `${t("todos.date_label")}, ${whenSpoken}` : t("todos.date_label")}
        onPress={onWhen}
        testID="todo-quick-add-when"
      />
      <IconButton
        name="list"
        color={subtaskCount ? C.primary : C.textSecondary}
        style={[s.tool, subtaskCount > 0 && s.toolOn]}
        disabled={subtaskCount >= MAX_SUBTASKS}
        accessibilityLabel={t("todos.subtask_add")}
        onPress={onAddSubtask}
        testID="todo-quick-add-subtask"
      />
      <Pressable
        style={[s.send, !canSave && s.sendOff]}
        disabled={!canSave}
        onPress={onSave}
        accessibilityRole="button"
        accessibilityLabel={t("common.save")}
        accessibilityState={{ disabled: !canSave }}
        testID="todo-quick-add-send"
      >
        {/* A tick: it adds a to-do, not sends a message. */}
        <Icon name="check" size={IconSize.sm} color={C.onPrimary} />
      </Pressable>
    </View>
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
