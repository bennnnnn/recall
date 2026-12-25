import { useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, ScrollView, StyleSheet, Text, useWindowDimensions, View } from "react-native";
import { useTranslation } from "react-i18next";

import { useAccountSession } from "@/contexts/accountSession";
import { isChatTitleGenerating, subscribeChatChanges } from "@/features/chat/drawer/drawer";
import { isChatListDropped, subscribeChatList } from "@/features/chat/model/chatListCache";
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

/** What this phone changed in chats while the card can be open: a new title, archived; null, deleted. */
type ChatEdits = ReadonlyMap<string, Partial<Chat> | null>;

/** Longer than a change takes to reach the server: one made this long before the card opened is in
 * what it reads, and may have been undone since (unarchived in Settings). */
const EDIT_LANDS_MS = 60_000;

/** A month with `edits` made on its chats; a day left with none goes. */
function withEdits(read: MonthRead | undefined, edits: ChatEdits): MonthRead | undefined {
  if (!read || read === "failed" || edits.size === 0) return read;
  const kept = (chats: Chat[]) => chats.flatMap((chat) => {
    const edit = edits.get(chat.id);
    return edit === null || edit?.archived ? [] : [edit ? { ...chat, ...edit } : chat];
  });
  return Object.fromEntries(Object.entries(read)
    .map(([day, chats]) => [day, kept(chats)] as const).filter(([, chats]) => chats.length > 0));
}

/** The edits made while the card is open or just before: a month read before one reached the server
 * holds the chat as it was, and may land after it. `pins` counts the pins changed: one moves a chat
 * to other days (the server files an unpinned one by its last reply), so only a new read has them. */
function useChatEdits(open: boolean): { edits: ChatEdits; pins: number } {
  const [edits, setEdits] = useState<ChatEdits>(new Map());
  const [pins, setPins] = useState(0);
  const notedAt = useRef(new Map<string, number>());
  useEffect(() => {
    if (!open) return;
    const landing = (id: string) => Date.now() - (notedAt.current.get(id) ?? 0) <= EDIT_LANDS_MS;
    setEdits((before) => new Map([...before].filter(([id]) => landing(id))));
  }, [open]);
  useEffect(() => {
    const note = (id: string, edit: Partial<Chat> | null) => {
      notedAt.current.set(id, Date.now());
      setEdits((before) => {
        const last = before.get(id);
        return last === null ? before : new Map(before).set(id, edit && { ...last, ...edit });
      });
    };
    const stops = [
      subscribeChatChanges((id, patch) => {
        if (patch) note(id, patch);
        if (patch?.pinned !== undefined) setPins((count) => count + 1);
      }),
      // Settings drops the list when it brings a chat back from the archive.
      subscribeChatList(() => {
        if (isChatListDropped()) setEdits((before) => new Map([...before].filter(([, edit]) => !edit?.archived)));
      }),
      onAppEvent("chatsDeleted", ({ chatIds }) => {
        // Delete all is in Settings: the drawer, and this card with it, is closed by then.
        if (chatIds !== "all") for (const id of chatIds) note(id, null);
      }),
    ];
    return () => stops.forEach((stop) => stop());
  }, []);
  return { edits, pins };
}

/** Each month's chats, read once an opening as it is first shown; `retry` reads a failed one again. */
function useMonthChats(open: boolean, month: string) {
  // The phone's zone decides each message's day: changed in Settings, the months are read again.
  const { edits, pins } = useChatEdits(open);
  const key = `${month} ${getDeviceTimezone()} ${pins}`;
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
  return { read: useMemo(() => withEdits(read, edits), [read, edits]), retry };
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
            title={displayChatTitle(chat.title, { generating: isChatTitleGenerating(chat.id) }, t)}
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
