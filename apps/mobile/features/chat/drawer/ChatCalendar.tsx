import { useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, ScrollView, StyleSheet, Text, useWindowDimensions, View } from "react-native";
import { useTranslation } from "react-i18next";

import { useAccountSession } from "@/contexts/accountSession";
import { displayChatTitle } from "@/features/chat/model/title";
import { api, type Chat } from "@/lib/api";
import type { YearMonth } from "@/lib/datetime/calendarGrid";
import { getDeviceTimezone } from "@/lib/datetime/deviceTimezone";
import { localDayKey } from "@/lib/datetime/dayKey";
import { formatDate } from "@/lib/datetime/format";
import { onAppEvent } from "@/lib/appEvents";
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

/** A month without the chats deleted since the card opened; a day left with none goes. */
function withoutDeleted(read: MonthRead | undefined, deleted: ReadonlySet<string>): MonthRead | undefined {
  if (!read || read === "failed" || deleted.size === 0) return read;
  return Object.fromEntries(Object.entries(read)
    .map(([day, chats]) => [day, chats.filter((chat) => !deleted.has(chat.id))] as const)
    .filter(([, chats]) => chats.length > 0));
}

/** The chats deleted while the drawer is up: a month read before a delete reached the server holds
 * its chat, and may land after it. */
function useDeletedChats(): ReadonlySet<string> {
  const [deleted, setDeleted] = useState<ReadonlySet<string>>(new Set());
  useEffect(() => onAppEvent("chatsDeleted", ({ chatIds }) => {
    // Delete all is in Settings: the drawer, and this card with it, is closed by then.
    if (chatIds !== "all") setDeleted((before) => new Set([...before, ...chatIds]));
  }), []);
  return deleted;
}

/** Each month's chats, read once an opening as it is first shown; `retry` reads a failed one again. */
function useMonthChats(open: boolean, month: string) {
  // The phone's zone decides each message's day: changed in Settings, the months are read again.
  const key = `${month} ${getDeviceTimezone()}`;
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
    api.chatCalendar(token, month).then((found) => keep(found.days), (error) => {
      keep("failed");
      reportFailure("chat_calendar", error);
    });
  }, [open, key, month, read, getToken]);

  const retry = () => setReads(({ [key]: _failed, ...rest }) => rest);
  const deleted = useDeletedChats();
  return { read: useMemo(() => withoutDeleted(read, deleted), [read, deleted]), retry };
}

type Props = {
  /** The day to open on; null while closed. */
  day: Date | null;
  onOpenChat: (id: string) => void;
  onClose: () => void;
};

/**
 * The chats of any day, from a month's heading in the drawer (owner, 2026-12-24): a dot marks
 * a day with chats, a tap lists them. A chat come back to is under each day the user wrote in
 * it, where the drawer has it under the last.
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
  if (wasOpen !== isOpen) {
    setWasOpen(isOpen);
    if (day) {
      setOpened(day);
      setShown(monthOf(day));
    }
  }
  const { read, retry } = useMonthChats(isOpen, monthKey(shown));
  const chatsOn = (date: Date) => (read && read !== "failed" ? read[localDayKey(date)] : undefined);

  const emptyMonth = read !== undefined && read !== "failed" && Object.keys(read).length === 0;

  // `inMonth` false: another month is shown, and no day of it picked yet.
  const under = (picked: Date, inMonth: boolean) => {
    if (read === "failed") {
      return (
        <View style={[s.middle, s.failed]}>
          <Text style={[s.note, s.failedNote]}>{t("drawer.cant_reach")}</Text>
          <Button title={t("common.retry")} variant="secondary" size="sm" onPress={retry} />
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
      <ScrollView key={localDayKey(picked)} nestedScrollEnabled keyboardShouldPersistTaps="handled" testID="chat-calendar-chats">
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
        onMonth: setShown,
      }}
      onCancel={onClose}
      footer={(picked) => {
        const inMonth = monthKey(monthOf(picked)) === monthKey(shown);
        return (
          <View>
            <Text style={s.day} accessibilityLiveRegion="polite">
              {inMonth && !emptyMonth ? formatDate(picked, "weekdayDate") : " "}
            </Text>
            <View testID="chat-calendar-room" style={{ height: chatsHeight(height) }}>{under(picked, inMonth)}</View>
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
    // Side by side: under each other they are taller than a short screen's room for them.
    failed: { flexDirection: "row" },
    failedNote: { flexShrink: 1 },
    note: { ...Type.secondary, color: theme.textSecondary, textAlign: "center" },
  });
}
