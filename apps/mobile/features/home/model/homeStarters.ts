/**
 * The home's first-run starters: three ways to begin, under the greeting, for someone who has
 * never chatted. One opens the scanner; the others put a question in the composer, which the
 * user sends or changes.
 *
 * Only while the account's chat list, as the server sent it this session, holds no chat: an
 * account that has chatted (an update, a reinstall, another phone) never sees them. Gone for
 * good on this phone once a chat exists or a first reply comes, or after the user hides them.
 */
import { useEffect, useState, useSyncExternalStore } from "react";

import { getCachedChatList, getChatListFetchedAt, subscribeChatList } from "@/features/chat/model/chatListCache";
import { allChatsFromGroups } from "@/features/chat/model/listSections";
import type { ChatList } from "@/lib/api";
import { onAppEvent } from "@/lib/appEvents";
import { createFilePref } from "@/lib/storage/filePrefs";
import type { IconName } from "@/ui/icons/names";

type Starter = {
  key: string;
  icon: IconName;
  /** What the row says; for an `ask`, also the question it puts in the composer. */
  labelKey: string;
  action: "scan" | "ask";
};

/** Homework from a photo, a subject taught step by step, and everyday help. */
export const STARTERS: readonly Starter[] = [
  { key: "scan", icon: "scan", labelKey: "chat.home.starter_scan", action: "scan" },
  { key: "learn", icon: "graduation-cap", labelKey: "chat.home.starter_learn", action: "ask" },
  { key: "write", icon: "pencil", labelKey: "chat.home.starter_write", action: "ask" },
];

/** Whether this phone is done with them; its session value forgotten (`reset`) is a relaunch. */
export const startersDone = createFilePref<boolean>(
  "recall.home-starters-done.txt",
  (raw) => raw === "1",
  (done) => (done ? "1" : "0"),
);

/** Never again on this phone. */
export function finishHomeStarters(): void {
  void startersDone.set(true);
}

// A new chat's first reply: the user has sent a message.
onAppEvent("chatTitleArrived", finishHomeStarters);

function hasChats(list: ChatList): boolean {
  return allChatsFromGroups(list).length > 0 || Boolean(list.next_cursor) || Boolean(list.archived_next_cursor);
}

/**
 * Whether the starters show now. Nothing until both the saved choice and the server's list are
 * read, so they never flash in front of someone who has chatted.
 */
export function useHomeStarters(): { shown: boolean; hide: () => void } {
  const [done, setDone] = useState<boolean | null>(() => startersDone.peek());
  const list = useSyncExternalStore(subscribeChatList, getCachedChatList, getCachedChatList);
  const chatted = list ? hasChats(list) : false;
  const listRead = list != null && getChatListFetchedAt() != null;

  useEffect(() => {
    if (done !== null) return;
    let live = true;
    void startersDone.get().then((saved) => {
      if (live) setDone(saved);
    });
    return () => {
      live = false;
    };
  }, [done]);

  useEffect(() => {
    if (!chatted || done !== false) return;
    finishHomeStarters();
    setDone(true);
  }, [chatted, done]);

  const hide = () => {
    finishHomeStarters();
    setDone(true);
  };
  return { shown: done === false && listRead && !chatted, hide };
}
