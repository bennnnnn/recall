/**
 * Whether this account has never chatted: its home's message box then types examples of what to
 * ask (`hooks/useTypedExamples.ts`). True only while the account's chat list, as the server sent
 * it this session, holds no chat, so an account that has chatted (an update, a reinstall, another
 * phone) is never taken for a new one. Over for good on this phone once a chat exists or a first
 * reply comes.
 */
import { useEffect, useState, useSyncExternalStore } from "react";

import { getCachedChatList, getChatListFetchedAt, subscribeChatList } from "@/features/chat/model/chatListCache";
import { allChatsFromGroups } from "@/features/chat/model/listSections";
import type { ChatList } from "@/lib/api";
import { onAppEvent } from "@/lib/appEvents";
import { createFilePref } from "@/lib/storage/filePrefs";

/** Whether it is over on this phone; its session value forgotten (`reset`) is a relaunch. */
export const firstRunOver = createFilePref<boolean>(
  "recall.first-run-over.txt",
  (raw) => raw === "1",
  (done) => (done ? "1" : "0"),
);

/** Never again on this phone; written once (every chat-list change asks). */
function endFirstRun(): void {
  if (firstRunOver.peek() === true) return;
  void firstRunOver.set(true);
}

function hasChats(list: ChatList): boolean {
  return allChatsFromGroups(list).length > 0 || Boolean(list.next_cursor) || Boolean(list.archived_next_cursor);
}

// A new chat's first reply, and any list that holds a chat, whether or not a home is up: a
// first turn over SSE or a picture sends no title event, and its chat may be deleted before
// the home shows again.
onAppEvent("chatTitleArrived", endFirstRun);
subscribeChatList(() => {
  const list = getCachedChatList();
  if (list && hasChats(list)) endFirstRun();
});

/** The account's list, as the server sent it this session, holds no chat. */
export function useNoChatsYet(): boolean {
  const list = useSyncExternalStore(subscribeChatList, getCachedChatList, getCachedChatList);
  return list != null && getChatListFetchedAt() != null && !hasChats(list);
}

/**
 * Whether this is the account's first run. False until both the saved choice and the server's
 * list are read, so no example flashes in front of someone who has chatted.
 */
export function useFirstRun(): boolean {
  const [done, setDone] = useState<boolean | null>(() => firstRunOver.peek());
  const list = useSyncExternalStore(subscribeChatList, getCachedChatList, getCachedChatList);
  const chatted = list ? hasChats(list) : false;
  const noChats = useNoChatsYet();

  useEffect(() => {
    if (done !== null) return;
    let live = true;
    void firstRunOver.get().then((saved) => {
      if (live) setDone(saved);
    });
    return () => {
      live = false;
    };
  }, [done]);

  useEffect(() => {
    if (!chatted || done !== false) return;
    endFirstRun();
    setDone(true);
  }, [chatted, done]);

  return done === false && noChats;
}
