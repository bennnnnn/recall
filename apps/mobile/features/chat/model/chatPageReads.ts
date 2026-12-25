import type { Dispatch, MutableRefObject, SetStateAction } from "react";

import type { IconName } from "@/ui/icons/names";
import type { ActionFeedbackTone } from "@/ui/feedback/ActionBanner";
import { api, type Message } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { reportFailure } from "@/lib/sentry";
import { sayUnlessOffline } from "@/lib/network/connectionLine";
import { MESSAGE_PAGE_SIZE } from "@/features/chat/model/constants";
import { writeCachedChatMessages } from "@/features/chat/model/messageCache";
import { showNewestPage } from "@/features/chat/model/messageMerge";
import type { EditThread } from "@/features/chat/model/threadEdit";
import { forgetChatIfGone } from "@/features/chat/model/chatGone";

/** Where a page that could not be read is said. */
export type PageBanner = {
  showActionBanner: (message: string, icon?: IconName, tone?: ActionFeedbackTone) => void;
  t: (key: string) => string;
};

/** What a failed read says: an older or a newer page its own line, the newest page or the
 * window a chat opens on "Couldn't load this chat". */
export type PageFailureKey = "chat.load_older_failed" | "chat.load_newer_failed" | "chat.load_failed";

/** A page that could not be read: Sentry hears of it, and the view that asked, still open (after
 * the connection check too), says so, unless it got no answer with the connection down (the
 * chat's offline card says that, `useOfflineRetry`). */
function pageReadFailed(
  error: unknown, read: Pick<LatestRead, "isCurrent" | "inView">, { showActionBanner, t }: PageBanner,
  chatId: string, failureKey: PageFailureKey,
) {
  // Deleted on another device: it goes, and the screen gives way to New chat.
  const shown = read.isCurrent();
  if (shown && forgetChatIfGone(chatId, error)) return;
  reportFailure("chat_page", error);
  // Nobody wants the page any more (a call hung up): no line, and no offline card, for it. Else the
  // reader asked for it where they are: the offline card does not pull them away.
  if (shown && read.inView()) sayUnlessOffline(error, () => { if (read.inView()) showActionBanner(t(failureKey), "alert-circle", "error"); }, { inPlace: true });
}

/** The API's 422 for a page anchored on a message the chat no longer holds (a regenerate
 * replaced that reply): the thread on screen is stale, so the newest page is read again. */
const INVALID_CURSOR_CODE = "invalid_cursor";

function isStaleAnchor(error: unknown): boolean {
  return error instanceof ApiRequestError && error.code === INVALID_CURSOR_CODE;
}

/** A failed older or newer page: true when its anchor is gone (the caller reads the newest
 * page); otherwise reported as any failed read. */
export function anchorGone(
  error: unknown, read: Pick<LatestRead, "isCurrent" | "inView">, banner: PageBanner,
  chatId: string, failureKey: PageFailureKey,
): boolean {
  if (isStaleAnchor(error) && read.isCurrent()) return true;
  pageReadFailed(error, read, banner, chatId, failureKey);
  return false;
}

type LatestRead = { token: string; chatId: string; isCurrent: () => boolean; inView: () => boolean };
/** The newest page asked for: on screen, not read (said so), or overtaken by another view. */
export type LatestOutcome = "shown" | "failed" | "left";
/** Who asked for the newest page: whether they still want it, and what they say when it fails. */
type Asker = { wanted: () => boolean; failureKey: PageFailureKey };
/** `jump`: the newest page, shared by all who ask while it is read; shown while one still wants it. */
export type PageRequest = LatestRead & { jump?: Promise<LatestOutcome>; wantedBy?: Asker[] };
type LatestDeps = PageBanner & {
  editThread: EditThread;
  setHasMoreOlder: Dispatch<SetStateAction<boolean>>;
  setHasMoreNewer: (value: boolean) => void;
  requestRef: MutableRefObject<PageRequest | null>;
  gapRef: MutableRefObject<string | null>;
  /** A window's last row; null at the live end, where no message is missing. */
  windowEnd: () => string | null;
};

/** The last to ask for the newest page who still waits for it. */
export const wantedNow = (read: PageRequest) => read.wantedBy?.findLast(({ wanted }) => wanted());

/** Read the newest page into the thread (a window going back to the end of it). */
export async function readLatestPage(read: PageRequest, deps: LatestDeps): Promise<LatestOutcome> {
  try {
    const page = await api.listMessages(read.token, read.chatId, { limit: MESSAGE_PAGE_SIZE });
    if (!read.isCurrent() || !wantedNow(read)) return "left";
    const windowEnd = deps.gapRef.current;
    deps.gapRef.current = null;
    deps.editThread((prev) => showNewestPage(prev, page.messages, windowEnd), "latest_page");
    deps.setHasMoreOlder(page.has_more);
    deps.setHasMoreNewer(false);
    void writeCachedChatMessages(read.chatId, page.messages, page.has_more);
    return "shown";
  } catch (error) {
    // The last to ask who still waits says it.
    const inView = () => read.inView() && wantedNow(read) !== undefined;
    pageReadFailed(error, { ...read, inView }, deps, read.chatId, wantedNow(read)?.failureKey ?? "chat.load_failed");
    if (!read.isCurrent()) return "left";
    deps.gapRef.current ??= deps.windowEnd();
    return "failed";
  } finally {
    if (read.isCurrent()) deps.requestRef.current = null;
  }
}

/** Show the window around `messageId`; false when it could not be read, or `wanted` no longer. */
export async function readWindowAround(read: LatestRead, messageId: string, wanted: () => boolean, deps: Omit<LatestDeps, "windowEnd">): Promise<boolean> {
  try {
    const page = await api.listMessages(read.token, read.chatId, { limit: MESSAGE_PAGE_SIZE, around: messageId });
    // The end asked for since (a send, a call): an old window now would take the new turn from it.
    if (!read.isCurrent() || !wanted() || page.messages.length === 0) return false;
    deps.gapRef.current = null;
    deps.editThread(page.messages, "window_around");
    deps.setHasMoreOlder(page.has_more);
    deps.setHasMoreNewer(page.has_more_after === true);
    return true;
  } catch (error) {
    // A hit whose message is gone: the caller opens the chat as it would without one.
    const inView = () => read.inView() && wanted(); // no longer wanted, its failure is not said
    if (!isStaleAnchor(error)) pageReadFailed(error, { ...read, inView }, deps, read.chatId, "chat.load_failed");
    return false;
  } finally {
    if (read.isCurrent()) deps.requestRef.current = null;
  }
}
