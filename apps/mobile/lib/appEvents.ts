/**
 * Changes one feature makes that another feature's cache follows. The feature that
 * owns a cache subscribes; the feature that made the change only announces it, so
 * no feature edits another's storage (code-health audit ARCH-10).
 */
import type { User } from "@/lib/api/types";

type AppEvents = {
  /**
   * Chats deleted: the gallery drops their photos and files, the drawer their rows, the chat
   * cache their threads. `"all"`: every chat of the account (Settings' Delete all chats).
   */
  chatsDeleted: { chatIds: readonly string[] | "all" };
  /** A photo or file deleted from the gallery: the chat that showed it reads again. */
  attachmentDeleted: { attachmentId: string; chatId: string | null };
  /** A picture saved into a chat (image generation): the gallery reads again. */
  attachmentAdded: { chatId: string };
  /**
   * A chat changed on the server while another was on screen (a Live Talk turn of a call left
   * behind): its kept page reads the server on its next open, not painting without the change.
   */
  chatPageStale: { chatId: string };
  /** A new chat's title came on its first reply's stream; null when the server's wait ran out. */
  chatTitleArrived: { chatId: string; title: string | null };
  /** The user tapped Send or Regenerate, whatever comes of it (offline, refused, failed). */
  replyAsked: Record<string, never>;
  /** A chat reply ended by itself: whole, or cut off or failed. One the user stopped says nothing. */
  replyEnded: { whole: boolean };
  /** A thumb on a reply. */
  replyRated: { up: boolean };
  /** The user tapped New chat: done with the one before. */
  newChatTapped: Record<string, never>;
  /** Memory changed outside the memory screens (a settings card in a chat). */
  memoryChanged: Record<string, never>;
  /** Notifications were allowed after a no: the reminders already saved can be scheduled. */
  alertsAllowed: Record<string, never>;
  /** The server saved a change this device made to these profile fields. */
  userUpdated: { fields: readonly (keyof User)[] };
};

type AppEventName = keyof AppEvents;
type Listener<K extends AppEventName> = (event: AppEvents[K]) => void;

const listeners: { [K in AppEventName]: Set<Listener<K>> } = {
  chatsDeleted: new Set(),
  attachmentDeleted: new Set(),
  attachmentAdded: new Set(),
  chatPageStale: new Set(),
  chatTitleArrived: new Set(),
  replyAsked: new Set(),
  replyEnded: new Set(),
  replyRated: new Set(),
  newChatTapped: new Set(),
  memoryChanged: new Set(),
  alertsAllowed: new Set(),
  userUpdated: new Set(),
};

/** Follow an event; the returned function stops following it. */
export function onAppEvent<K extends AppEventName>(name: K, listener: Listener<K>): () => void {
  const following = listeners[name] as Set<Listener<K>>;
  following.add(listener);
  return () => {
    following.delete(listener);
  };
}

/** Tell every follower. One follower that throws does not stop the others. */
export function emitAppEvent<K extends AppEventName>(name: K, event: AppEvents[K]): void {
  for (const listener of [...(listeners[name] as Set<Listener<K>>)]) {
    try {
      listener(event);
    } catch (error) {
      if (typeof __DEV__ !== "undefined" && __DEV__) console.warn(`[appEvents] ${name} follower failed`, error);
    }
  }
}
