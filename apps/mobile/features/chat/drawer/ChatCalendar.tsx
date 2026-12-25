import { useEffect, useMemo, useState } from "react";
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

  useEffect(() => {
    const token = getToken();
    if (!open || !token || read) return;
    let left = false;
    const keep = (result: MonthRead) => {
      if (!left) setReads((before) => ({ ...before, [key]: result }));
    };
    api.chatCalendar(token, key).then((found) => keep(found.days), (error) => {
      keep("failed");
      reportFailure("chat_calendar", error);
    });
    return () => {
      left = true;
    };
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
  // The day stays while the card fades out.
  const [opened, setOpened] = useState(() => day ?? new Date());
  const [shown, setShown] = useState(() => monthOf(opened));
  if (day && day !== opened) {
    setOpened(day);
    setShown(monthOf(day));
  }
  const { read, retry } = useMonthChats(day != null, monthKey(shown));
  const chatsOn = (date: Date) => (read && read !== "failed" ? read[localDayKey(date)] : undefined);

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
      const other = Object.keys(read).length ? "drawer.calendar_pick" : "drawer.calendar_empty_month";
      return <View style={s.middle}><Text style={s.note}>{t(inMonth ? "drawer.calendar_empty_day" : other)}</Text></View>;
    }
    return (
      <ScrollView keyboardShouldPersistTaps="handled" testID="chat-calendar-chats">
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
      visible={day != null}
      value={opened}
      browse={{
        title: t("drawer.calendar_title"),
        marked: (date) => chatsOn(date) !== undefined,
        markedLabel: t("drawer.calendar_marked"),
        onMonth: setShown,
      }}
      onCancel={onClose}
      footer={(picked) => {
        const inMonth = monthKey(monthOf(picked)) === monthKey(shown);
        return (
          <View>
            <Text style={s.day} accessibilityLiveRegion="polite">
              {inMonth ? formatDate(picked, "weekdayDate") : " "}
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
