import { useEffect, useMemo, useRef, useState, type ReactNode, type Ref } from "react";
import { Keyboard, Text, View, type HostInstance } from "react-native";
import { useTranslation } from "react-i18next";

import { Icon } from "@/ui/icons/Icon";
import { SelectMenu } from "@/ui/overlay/SelectMenu";
import { makeTodosStyles } from "@/features/todos/components/todosStyles";
import type { TodoDue } from "@/features/todos/model/dueDate";
import type { RecurrenceRule, Todo } from "@/lib/api";
import { isSameDay } from "@/lib/datetime/calendarGrid";
import { formatDate } from "@/lib/datetime/format";
import { findOverlappingReminder } from "@/features/todos/model/reminderOverlap";
import {
  DEFAULT_REMINDER_LEAD_MINUTES,
  normalizeReminderLeadMinutes,
  REMINDER_LEAD_OPTIONS,
} from "@/features/todos/model/reminderTiming";
import type { RemindAt } from "@/features/todos/hooks/useRemindAt";
import { TodoWhenDialog } from "@/features/todos/components/TodoWhenDialog";
import { dayLabel } from "@/features/todos/model/whenLabel";
import { repeatMessageKey } from "@/features/todos/model/repeatLabel";
import { dateOnly, defaultDueDate } from "@/features/todos/model/dueDate";
import { RECURRENCE_RULES } from "@/lib/api/types";
import { timeFromDate, withTimeOfDay } from "@/lib/datetime/clockDial";
import { TimePickerDialog } from "@/ui/pickers/TimePickerDialog";
import { IconSize } from "@/ui/icons/sizes";
import { useTheme } from "@/lib/theme/colors";
import { alertDialog } from "@/ui/overlay/dialogs";
import { ListRow } from "@/ui/list/ListRow";

const NO_REMINDER: RemindAt = { status: "none" };

/**
 * A to-do's when on its page, a line each: Date (opens the calendar a new to-do is given,
 * `TodoWhenDialog`, its Time and Repeat under the days), Time (the clock, with No time), Remind
 * at ("—" until there is a time), and Repeat (its choices). No remove buttons: No date and No
 * time are switches in the calendar and the clock.
 */
export function TodoDateFields({
  due,
  onDueChange,
  repeat,
  onRepeatChange,
  todos,
  excludeId,
  remindAt = NO_REMINDER,
  disabled,
  leadMinutes,
  onChangeLead,
}: {
  due: TodoDue | null;
  onDueChange: (due: TodoDue | null) => void;
  repeat: RecurrenceRule | null;
  onRepeatChange: (rule: RecurrenceRule | null) => void;
  todos: Todo[];
  excludeId?: string;
  /** When its reminder goes out, the server's (`useRemindAt`): Remind at on the detail page. */
  remindAt?: RemindAt;
  disabled?: boolean;
  /** The profile's reminder lead, which the Remind at menu sets. */
  leadMinutes?: number;
  onChangeLead?: (minutes: number) => Promise<void>;
}) {
  const { t } = useTranslation();
  const C = useTheme();
  const s = useMemo(() => makeTodosStyles(C), [C]);
  const [remindOpen, setRemindOpen] = useState(false);
  const [whenOpen, setWhenOpen] = useState(false);
  const [timeOpen, setTimeOpen] = useState(false);
  const [repeatOpen, setRepeatOpen] = useState(false);
  const repeatRowRef = useRef<HostInstance>(null);
  // An answer from a window no longer open, or from this page once it is gone, is dropped.
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const answer = (open: boolean, apply: () => void) => {
    if (mounted.current && open && !disabled) apply();
  };
  const [savingLead, setSavingLead] = useState(false);
  const remindRowRef = useRef<HostInstance>(null);
  const lead = normalizeReminderLeadMinutes(leadMinutes ?? DEFAULT_REMINDER_LEAD_MINUTES);
  // The server's instant (the lead time, after quiet hours); "—" until it is known. Quiet
  // hours can move it to the next morning, and a lead before midnight to the evening before:
  // then it names its day.
  const remindAtLabel = remindAt.status !== "at"
    ? "—"
    : formatDate(remindAt.at, due && isSameDay(remindAt.at, due.date) ? "time" : "weekdayTime");
  const leadLabel = t("settings.reminder_lead_value", { count: lead });

  // Only a time can share its slot with another reminder.
  const overlap = useMemo(
    () =>
      due?.hasTime
        ? findOverlappingReminder(todos, due.date, excludeId ? { excludeId } : undefined)
        : null,
    [todos, due, excludeId],
  );
  const day = due ? dayLabel(due.date, t) : null;
  const timeText = due?.hasTime ? formatDate(due.date, "time") : t("todos.no_time");
  const repeatText = t(repeatMessageKey(repeat));
  const hasReminder = Boolean(due?.hasTime) && remindAt.status !== "none";

  return (
      <>
      <ReviewList>
        <ReviewRow
          icon="calendar"
          label={t("todos.date_label")}
          value={day ?? t("todos.add_date")}
          disabled={disabled}
          onPress={() => {
            // Opening the calendar changes nothing, and asks nothing: saving a time, which
            // brings a reminder, asks for alerts then (useTodosActions.askForAlerts).
            Keyboard.dismiss();
            setWhenOpen(true);
          }}
          accessibilityLabel={day ? `${t("todos.change_due")}, ${day}` : t("todos.add_date")}
          testID="todo-page-when"
        />
        <ReviewRow
          icon="clock"
          label={t("todos.time_label")}
          value={timeText}
          disabled={disabled}
          onPress={() => {
            Keyboard.dismiss();
            setTimeOpen(true);
          }}
          accessibilityLabel={`${t("todos.time_label")}, ${timeText}`}
          testID="todo-page-time"
        />
        {/* Always a line; with no time there is no reminder: "—", and nothing to open. */}
        <ReviewRow
          ref={remindRowRef}
          icon="bell"
          label={t("todos.remind_at")}
          value={hasReminder ? remindAtLabel : "—"}
          disabled={disabled || savingLead || !hasReminder}
          onPress={() => {
            Keyboard.dismiss();
            setRemindOpen(true);
          }}
          accessibilityLabel={!hasReminder
            ? t("todos.remind_at")
            : remindAt.status === "at"
              ? `${t("todos.remind_at")}, ${remindAtLabel}, ${leadLabel}`
              : `${t("todos.remind_at")}, ${leadLabel}`}
        />
        <ReviewRow
          ref={repeatRowRef}
          icon="repeat"
          label={t("todos.repeat_label")}
          value={repeatText}
          disabled={disabled}
          onPress={() => {
            Keyboard.dismiss();
            setRepeatOpen(true);
          }}
          accessibilityLabel={`${t("todos.repeat_label")}, ${repeatText}`}
          testID="todo-page-repeat"
        />
        {overlap ? (
          <View style={s.overlapNote}>
            <Icon name="info" size={IconSize.xs} color={C.danger} />
            <Text style={s.overlapNoteText}>
              {t("todos.overlap_inline", { title: overlap.content })}
            </Text>
          </View>
        ) : null}
      </ReviewList>
      <SelectMenu
        visible={remindOpen}
        anchorRef={remindRowRef}
        options={REMINDER_LEAD_OPTIONS.map((minutes) => ({
          key: String(minutes),
          label: t("settings.reminder_lead_value", { count: minutes }),
        }))}
        selectedKey={String(lead)}
        disabled={disabled || savingLead}
        onSelect={(key) => {
          const minutes = normalizeReminderLeadMinutes(Number(key));
          if (!onChangeLead || minutes === lead) return;
          setSavingLead(true);
          void onChangeLead(minutes)
            .catch(() => { void alertDialog({ title: t("todos.error_reminder_lead") }); })
            .finally(() => setSavingLead(false));
        }}
        onClose={() => setRemindOpen(false)}
      />
      {/* Time: the clock, with No time; a time on an undated to-do is today's. */}
      <TimePickerDialog
        visible={timeOpen && !disabled}
        value={timeFromDate(due?.hasTime ? due.date : defaultDueDate())}
        onConfirm={(time) => answer(timeOpen, () => {
          onDueChange({ date: withTimeOfDay(due?.date ?? startOfToday(), time), hasTime: true });
          setTimeOpen(false);
        })}
        onCancel={() => setTimeOpen(false)}
        none={{
          label: t("todos.no_time"),
          onConfirm: () => answer(timeOpen, () => {
            if (due?.hasTime) onDueChange(dateOnly(due.date));
            setTimeOpen(false);
          }),
        }}
      />
      {/* Repeat: its choices; one picked on an undated to-do makes it today's. */}
      <SelectMenu
        visible={repeatOpen && !disabled}
        anchorRef={repeatRowRef}
        options={[
          { key: "none", label: t("todos.repeat_none") },
          ...RECURRENCE_RULES.map((rule) => ({ key: rule, label: t(repeatMessageKey(rule)) })),
        ]}
        selectedKey={repeat ?? "none"}
        onSelect={(key) => answer(repeatOpen, () => {
          if (key !== "none" && !due) onDueChange(dateOnly(new Date()));
          onRepeatChange(key === "none" ? null : (key as RecurrenceRule));
        })}
        onClose={() => setRepeatOpen(false)}
      />
      <TodoWhenDialog
        visible={whenOpen && !disabled}
        due={due}
        repeat={repeat}
        onConfirm={(nextDue, nextRepeat) => {
          onDueChange(nextDue);
          // A repeat needs a date: it goes with it.
          onRepeatChange(nextDue ? nextRepeat : null);
        }}
        onClose={() => setWhenOpen(false)}
      />
      </>
    );
}

function startOfToday(): Date {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

function ReviewRow({
  icon,
  label,
  value,
  disabled,
  inset = false,
  onPress,
  accessibilityLabel,
  ref,
  testID,
}: {
  icon?: "calendar" | "clock" | "bell" | "repeat";
  label: string;
  value: string;
  disabled?: boolean;
  inset?: boolean;
  onPress: () => void;
  accessibilityLabel: string;
  ref?: Ref<HostInstance>;
  testID?: string;
}) {
  const C = useTheme();
  return (
    <ListRow
      ref={ref}
      appearance="plain"
      icon={icon}
      iconColor={C.textSecondary}
      title={label}
      detail={value}
      detailStyle="pill"
      inset={inset}
      disabled={disabled}
      onPress={onPress}
      accessibilityLabel={accessibilityLabel}
      testID={testID}
    />
  );
}

function ReviewList({ children }: { children: ReactNode }) {
  const C = useTheme();
  const s = useMemo(() => makeTodosStyles(C), [C]);
  return <View style={s.reviewList}>{children}</View>;
}
