import { useEffect, useMemo, useRef, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { dateOnly, defaultDueDate, withCalendarDate, type TodoDue } from "@/features/todos/model/dueDate";
import { repeatMessageKey } from "@/features/todos/model/repeatLabel";
import type { RecurrenceRule } from "@/lib/api";
import { RECURRENCE_RULES } from "@/lib/api/types";
import { timeFromDate, withTimeOfDay } from "@/lib/datetime/clockDial";
import { formatDate } from "@/lib/datetime/format";
import { selection } from "@/lib/haptics";
import type { Translate } from "@/lib/i18n/translate";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import type { IconName } from "@/ui/icons/names";
import { IconSize } from "@/ui/icons/sizes";
import { SelectMenu } from "@/ui/overlay/SelectMenu";
import { DatePickerDialog } from "@/ui/pickers/DatePickerDialog";
import { TimePickerDialog } from "@/ui/pickers/TimePickerDialog";

type Props = {
  visible: boolean;
  due: TodoDue | null;
  repeat: RecurrenceRule | null;
  onConfirm: (due: TodoDue | null, repeat: RecurrenceRule | null) => void;
  onClose: () => void;
};

/** What the calendar holds while it is open: nothing is the to-do's until OK. */
type Pending = { date: Date; hasTime: boolean; repeat: RecurrenceRule | null };

/** The repeat choices: none, then each rule. */
function repeatOptions(t: Translate) {
  return [
    { key: "none", label: t("todos.repeat_none") },
    ...RECURRENCE_RULES.map((rule) => ({ key: rule, label: t(repeatMessageKey(rule)) })),
  ];
}

function startOfToday(): Date {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

/**
 * A new to-do's when, in one calendar: the days, then Time and Repeat under them. Time opens
 * the clock and Repeat the repeat choices; each comes back to the calendar with the day kept.
 * OK sets all three; Cancel leaves the to-do as it was. "No date" and "No time" are switches in
 * the windows: on, OK takes the date (or the time) off. With No date on, the Time and Repeat
 * rows are off (OK drops them too), so the calendar is never left with it on: coming back
 * would start the calendar over, No date off.
 */
export function TodoWhenDialog({ visible, due, repeat, onConfirm, onClose }: Props) {
  const { t } = useTranslation();
  const [step, setStep] = useState<"date" | "time" | "repeat" | null>(null);
  const [pending, setPending] = useState<Pending>({ date: new Date(), hasTime: false, repeat: null });

  // An answer from a calendar no longer open (closed, saving, another to-do's, or this one
  // gone) is dropped: only the open one's OK changes the to-do.
  const live = useRef(false);
  useEffect(() => {
    live.current = visible;
    return () => { live.current = false; };
  }, [visible]);
  const answer = (apply: () => void) => {
    if (live.current) apply();
  };

  useEffect(() => {
    if (!visible) {
      setStep(null);
      return;
    }
    setPending({ date: due?.date ?? startOfToday(), hasTime: due?.hasTime ?? false, repeat });
    setStep("date");
    // eslint-disable-next-line react-hooks/exhaustive-deps -- each opening starts from the to-do as it is
  }, [visible]);

  /** The day picked so far, kept while the clock or the repeat choices are open. */
  const keepDay = (draft: Date) =>
    setPending((current) => ({ ...current, date: current.hasTime ? withCalendarDate(current.date, draft) : draft }));

  return (
    <>
      <DatePickerDialog
        visible={step === "date"}
        value={pending.date}
        // No date: a switch under the rows; on, OK leaves the to-do without one (its time and
        // repeat go with it). The window stays open until OK.
        none={{
          label: t("todos.no_date"),
          onConfirm: () => answer(() => {
            onConfirm(null, null);
            onClose();
          }),
        }}
        onConfirm={(draft) => answer(() => {
          const date = pending.hasTime ? withCalendarDate(pending.date, draft) : draft;
          onConfirm(pending.hasTime ? { date, hasTime: true } : dateOnly(date), pending.repeat);
          onClose();
        })}
        onCancel={onClose}
        testID="todo-when"
        footer={(draft, noDate) => (
          <View>
            <WhenRow
              icon="clock"
              label={t("todos.time_label")}
              value={pending.hasTime && !noDate ? formatDate(pending.date, "time") : t("todos.no_time")}
              disabled={noDate}
              onPress={() => { keepDay(draft); setStep("time"); }}
              testID="todo-when-time"
            />
            <WhenRow
              icon="repeat"
              label={t("todos.repeat_label")}
              value={t(repeatMessageKey(noDate ? null : pending.repeat))}
              disabled={noDate}
              onPress={() => { keepDay(draft); setStep("repeat"); }}
              testID="todo-when-repeat"
            />
          </View>
        )}
      />
      <TimePickerDialog
        visible={step === "time"}
        value={timeFromDate(pending.hasTime ? pending.date : defaultDueDate())}
        onConfirm={(time) => {
          setPending((current) => ({ ...current, date: withTimeOfDay(current.date, time), hasTime: true }));
          setStep("date");
        }}
        onCancel={() => setStep("date")}
        // The time alone comes off here; the day stays. Taking the date off took the time too.
        // No time: a switch under the dial; on, OK takes the time off and keeps the day.
        none={{
          label: t("todos.no_time"),
          onConfirm: () => {
            setPending((current) => ({ ...current, date: dateOnly(current.date).date, hasTime: false }));
            setStep("date");
          },
        }}
      />
      <SelectMenu
        visible={step === "repeat"}
        options={repeatOptions(t)}
        selectedKey={pending.repeat ?? "none"}
        onSelect={(key) => setPending((current) => ({ ...current, repeat: key === "none" ? null : (key as RecurrenceRule) }))}
        onClose={() => setStep("date")}
      />
    </>
  );
}

/** A row under the days: what it sets, its value, and a chevron to the window that sets it. */
function WhenRow({ icon, label, value, disabled = false, onPress, testID }: {
  icon: IconName;
  label: string;
  value: string;
  disabled?: boolean;
  onPress: () => void;
  testID: string;
}) {
  const C = useTheme();
  const s = useMemo(() => makeStyles(C), [C]);
  return (
    <Pressable
      style={({ pressed }) => [s.row, pressed && s.pressed, disabled && s.disabled]}
      disabled={disabled}
      onPress={() => {
        selection();
        onPress();
      }}
      accessibilityRole="button"
      accessibilityLabel={`${label}, ${value}`}
      accessibilityState={{ disabled }}
      testID={testID}
    >
      <Icon name={icon} size={IconSize.sm} color={C.textSecondary} />
      <Text style={s.label}>{label}</Text>
      <Text style={s.value} numberOfLines={1}>{value}</Text>
      <Icon name="chevron-right" size={IconSize.xs} color={C.textTertiary} />
    </Pressable>
  );
}

function makeStyles(C: Theme) {
  return StyleSheet.create({
    row: { flexDirection: "row", alignItems: "center", gap: Space.sm, minHeight: Space.minTouch },
    pressed: { opacity: 0.7 },
    disabled: { opacity: 0.4 },
    label: { ...Type.body, color: C.text, flex: 1 },
    value: { ...Type.secondary, ...Weight.medium, color: C.primary, flexShrink: 1 },
  });
}
