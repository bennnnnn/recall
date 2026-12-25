import { useEffect, useMemo, useRef, useState } from "react";

import { useAccountSession } from "@/contexts/accountSession";
import { subscribeChatChanges } from "@/features/chat/drawer/drawer";
import { isChatListDropped, subscribeChatList } from "@/features/chat/model/chatListCache";
import { api, type Chat } from "@/lib/api";
import { getDeviceTimezone } from "@/lib/datetime/deviceTimezone";
import { onAppEvent } from "@/lib/appEvents";
import { reportFailure } from "@/lib/sentry";

/** A month's chats by day ("2026-11-12"), or that its read failed. */
type MonthRead = Record<string, Chat[]> | "failed";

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
        // A new chat's whole row (it has an id) and an archive say `pinned` too, and move nothing.
        const moved = patch?.pinned !== undefined && patch.id === undefined && !patch.archived;
        if (moved) setPins((count) => count + 1);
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

/**
 * Each month's chats, read once an opening as it is first shown; `retry` reads a failed one again.
 * No cache to share: nothing outlives the opening, so nothing old is ever painted.
 */
export function useMonthChats(open: boolean, month: string) {
  // The phone's zone decides each message's day: changed in Settings, the months are read again.
  const { edits, pins } = useChatEdits(open);
  const key = `${month} ${getDeviceTimezone()} ${pins}`;
  const { getToken } = useAccountSession();
  const [reads, setReads] = useState<Record<string, MonthRead>>({});
  const [wasOpen, setWasOpen] = useState(open);
  if (wasOpen !== open) {
    setWasOpen(open);
    // Closed, only the month still fading out is kept: the drawer never unmounts.
    setReads(({ [key]: shown }) => (open || !shown ? {} : { [key]: shown }));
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
