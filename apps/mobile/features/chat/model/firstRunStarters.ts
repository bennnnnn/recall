/**
 * When the home's first-run starters show (`features/home/components/HomeStarters.tsx`): only
 * while the account's chat list, as the server sent it this session, holds no chat, so an
 * account that has chatted (an update, a reinstall, another phone) never sees them. Gone for
 * good on this phone once a chat exists or a first reply comes, or after the user hides them.
 */
import { useEffect, useState, useSyncExternalStore } from "react";

import { getCachedChatList, getChatListFetchedAt, subscribeChatList } from "@/features/chat/model/chatListCache";
import { allChatsFromGroups } from "@/features/chat/model/listSections";
import type { ChatList } from "@/lib/api";
import { onAppEvent } from "@/lib/appEvents";
import { createFilePref } from "@/lib/storage/filePrefs";

/** Whether this phone is done with them; its session value forgotten (`reset`) is a relaunch. */
export const startersDone = createFilePref<boolean>(
  "recall.home-starters-done.txt",
  (raw) => raw === "1",
  (done) => (done ? "1" : "0"),
);

/** Never again on this phone; written once (every chat-list change asks). */
function finishStarters(): void {
  if (startersDone.peek() === true) return;
  void startersDone.set(true);
}

function hasChats(list: ChatList): boolean {
  return allChatsFromGroups(list).length > 0 || Boolean(list.next_cursor) || Boolean(list.archived_next_cursor);
}

// A new chat's first reply, and any list that holds a chat, whether or not a home is up: a
// first turn over SSE or a picture sends no title event, and its chat may be deleted before
// the home shows again.
onAppEvent("chatTitleArrived", finishStarters);
subscribeChatList(() => {
  const list = getCachedChatList();
  if (list && hasChats(list)) finishStarters();
});

/**
 * Whether the starters show now. Nothing until both the saved choice and the server's list are
 * read, so they never flash in front of someone who has chatted.
 */
export function useFirstRunStarters(): { shown: boolean; hide: () => void } {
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
    finishStarters();
    setDone(true);
  }, [chatted, done]);

  const hide = () => {
    finishStarters();
    setDone(true);
  };
  return { shown: done === false && listRead && !chatted, hide };
}
