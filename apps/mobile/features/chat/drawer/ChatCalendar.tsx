import { useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, ScrollView, StyleSheet, Text, useWindowDimensions, View } from "react-native";
import { useTranslation } from "react-i18next";

import { useAccountSession } from "@/contexts/accountSession";
import { displayChatTitle } from "@/features/chat/model/title";
import { api, type Chat } from "@/lib/api";
import type { YearMonth } from "@/lib/datetime/calendarGrid";
import { localDayKey } from "@/lib/datetime/dayKey";
import { formatDate } from "@/lib/datetime/format";
import { reportFailure } from "@/lib/sentry";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type, Weight } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { ListRow } from "@/ui/list/ListRow";
import { DatePickerDialog } from "@/ui/pickers/DatePickerDialog";

/**
 * Room under the days for three chats; more scroll. One height, so the card stays still. A short
 * screen (iPhone SE) has room for one and a half under a month of six weeks.
 */
const SHORT_SCREEN = 740;
const chatsHeight = (screen: number) => Space.minTouch * (screen < SHORT_SCREEN ? 1.5 : 3);

/** A month's chats by day ("2026-11-12"), or that its read failed. */
type MonthRead = Record<string, Chat[]> | "failed";

const monthOf = (date: Date): YearMonth => ({ year: date.getFullYear(), month: date.getMonth() });
/** A day's key ("2026-11-02") as that day on this phone. */
function dateOfDayKey(key: string): Date {
  const [year, month, date] = key.split("-").map(Number);
  return new Date(year, month - 1, date);
}
const monthKey = ({ year, month }: YearMonth) => `${year}-${String(month + 1).padStart(2, "0")}`;

/** Each month's chats, read once an opening as it is first shown; `retry` reads a failed one again. */
function useMonthChats(open: boolean, key: string) {
  const { getToken } = useAccountSession();
  const [reads, setReads] = useState<Record<string, MonthRead>>({});
  const [wasOpen, setWasOpen] = useState(open);
  if (wasOpen !== open) {
    setWasOpen(open);
    if (open) setReads({});
  }
  const read = reads[key];
  // The opening's reads under way: a month left while it is read is kept when it lands.
  const asked = useRef(new Set<string>());
  useEffect(() => {
    asked.current = new Set();
    return () => {
      asked.current = new Set();
    };
  }, [open]);

  useEffect(() => {
    const token = getToken();
    const opening = asked.current;
    if (!open || !token || read || opening.has(key)) return;
    opening.add(key);
    const keep = (result: MonthRead) => {
      if (asked.current !== opening) return;
      opening.delete(key);
      setReads((before) => ({ ...before, [key]: result }));
    };
    api.chatCalendar(token, key).then((found) => keep(found.days), (error) => {
      keep("failed");
      reportFailure("chat_calendar", error);
    });
  }, [open, key, read, getToken]);

  const retry = () => setReads(({ [key]: _failed, ...rest }) => rest);
  return { read, retry };
}

type Props = {
  /** The day to open on; null while closed. */
  day: Date | null;
  onOpenChat: (id: string) => void;
  onClose: () => void;
};

/**
 * The chats of any day, from a month's heading in the drawer (owner, 2026-12-24): a dot marks
 * a day the user wrote on, a tap lists its chats. It goes by the messages, so a chat come back
 * to is under each of its days, where the drawer has it under the last.
 */
export function ChatCalendar({ day, onOpenChat, onClose }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const { height } = useWindowDimensions();
  // Set at each opening, not at each new day: the same heading opens on its month again after
  // another was looked at. The day stays while the card fades out.
  const isOpen = day != null;
  const [wasOpen, setWasOpen] = useState(isOpen);
  const [opened, setOpened] = useState(() => day ?? new Date());
  const [shown, setShown] = useState(() => monthOf(opened));
  const [settled, setSettled] = useState(false);
  if (wasOpen !== isOpen) {
    setWasOpen(isOpen);
    if (day) {
      setOpened(day);
      setShown(monthOf(day));
      setSettled(false);
    }
  }
  const { read, retry } = useMonthChats(isOpen, monthKey(shown));
  // The heading's day is its newest chat's last reply, which can come on a day the user wrote
  // nothing (a regenerated one): then it opens on the month's last day they did.
  if (isOpen && wasOpen && !settled && read && read !== "failed") {
    setSettled(true);
    const last = Object.keys(read).sort().at(-1);
    if (last && !read[localDayKey(opened)]) setOpened(dateOfDayKey(last));
  }
  const chatsOn = (date: Date) => (read && read !== "failed" ? read[localDayKey(date)] : undefined);

  const emptyMonth = read !== undefined && read !== "failed" && Object.keys(read).length === 0;

  // `inMonth` false: another month is shown, and no day of it picked yet.
  const under = (picked: Date, inMonth: boolean) => {
    if (read === "failed") {
      return (
        <View style={s.middle}>
          <Text style={s.note}>{t("drawer.cant_reach")}</Text>
          <Button title={t("common.retry")} variant="secondary" onPress={retry} />
        </View>
      );
    }
    if (!read) return <View style={s.middle}><ActivityIndicator color={theme.primary} /></View>;
    const chats = inMonth ? chatsOn(picked) : undefined;
    if (!chats) {
      const note = emptyMonth ? "empty_month" : inMonth ? "empty_day" : "pick";
      return <View style={s.middle}><Text style={s.note}>{t(`drawer.calendar_${note}`)}</Text></View>;
    }
    return (
      <ScrollView key={localDayKey(picked)} keyboardShouldPersistTaps="handled" testID="chat-calendar-chats">
        {chats.map((chat) => (
          <ListRow
            key={chat.id}
            appearance="plain"
            title={displayChatTitle(chat.title, { generating: false }, t)}
            numberOfLines={1}
            onPress={() => {
              onClose();
              onOpenChat(chat.id);
            }}
            testID={`chat-calendar-chat-${chat.id}`}
          />
        ))}
      </ScrollView>
    );
  };

  return (
    <DatePickerDialog
      visible={isOpen}
      value={opened}
      browse={{
        title: t("drawer.calendar_title"),
        marked: (date) => chatsOn(date) !== undefined,
        markedLabel: t("drawer.calendar_marked"),
        onMonth: (month) => {
          setShown(month);
          setSettled(true);
        },
      }}
      onCancel={onClose}
      footer={(picked) => {
        const inMonth = monthKey(monthOf(picked)) === monthKey(shown);
        return (
          <View>
            <Text style={s.day} accessibilityLiveRegion="polite">
              {inMonth && !emptyMonth ? formatDate(picked, "weekdayDate") : " "}
            </Text>
            <View style={{ height: chatsHeight(height) }}>{under(picked, inMonth)}</View>
          </View>
        );
      }}
      testID="chat-calendar"
    />
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    day: { ...Type.label, ...Weight.semibold, color: theme.textSecondary },
    middle: { flex: 1, alignItems: "center", justifyContent: "center", gap: Space.sm },
    note: { ...Type.secondary, color: theme.textSecondary, textAlign: "center" },
  });
}
