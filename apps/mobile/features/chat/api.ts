import { request, requestRevalidated } from "@/lib/api/client";
import { confirmedDelete } from "@/lib/api/confirmedDelete";
import { apiPath, withQuery } from "@/lib/api/path";
import { ApiRequestError } from "@/lib/api/errorBody";
import { shareEmptyChatCheck } from "@/features/chat/model/draftLogic";
import { getDeviceTimezone } from "@/lib/datetime/deviceTimezone";
import type {
  Chat,
  ChatCalendar,
  ChatList,
  Feedback,
  FeedbackDetail,
  Message,
  MessagePage,
  Page,
} from "@/lib/api/types";

/** `value`: `latex` is the line to show. The other kinds are worded in the app's language. */
export type CalculatorAnswer = {
  kind: "value" | "no_solution" | "no_real_solution" | "all_real" | "true" | "false" | null;
  latex: string;
};

/** The server gives a solve five seconds, and a new key drops the call before that. */
const CALCULATE_TIMEOUT_MS = 9_000;

function normalizeMessagePage(data: MessagePage | Message[]): MessagePage {
  if (Array.isArray(data)) {
    return { messages: data, has_more: false };
  }
  return data;
}

/**
 * The newest page, or the page `before` or `after` a message, or the window `around` one. A read
 * tied to a view carries its `signal`: a chat left before its page landed stops its read.
 */
async function listMessages(
  token: string,
  chatId: string,
  opts?: { limit?: number; before?: string; after?: string; around?: string; signal?: AbortSignal },
): Promise<MessagePage> {
  const params = new URLSearchParams();
  if (opts?.limit != null) params.set("limit", String(opts.limit));
  if (opts?.before) params.set("before", opts.before);
  if (opts?.after) params.set("after", opts.after);
  if (opts?.around) params.set("around", opts.around);
  const qs = params.toString();
  const messages = apiPath`/chats/${chatId}/messages`;
  const path = qs ? `${messages}?${qs}` : messages;
  // The newest page is read again on every visit; another, seldom.
  const init = opts?.signal ? { signal: opts.signal } : undefined;
  const data = opts?.before || opts?.after || opts?.around
    ? await request<MessagePage | Message[]>(path, token, init)
    : await requestRevalidated<MessagePage | Message[]>(path, token, init);
  return normalizeMessagePage(data);
}

/**
 * GET /chats, grouped by day in the phone's zone, the one it files a chat it inserts
 * itself in: the profile's copy of the zone lags a flight until the next sync. A new
 * zone is a new path, so the list kept for the old one is never revalidated for it.
 */
function chatListPath(cursor?: string): string {
  return withQuery("/chats", { cursor: cursor || undefined, client_timezone: getDeviceTimezone() });
}

const ALL_MESSAGES_BATCH = 100;
// A walk restarted this often by regenerates keeps the newest messages it has read.
const ALL_MESSAGES_RESTARTS = 2;

function isInvalidCursor(error: unknown): boolean {
  return error instanceof ApiRequestError && error.code === "invalid_cursor";
}

/** Every message, oldest first, read a page at a time back from the newest (copy and
 * share). A regenerate during the walk removes the message the next page is anchored on
 * (422 `invalid_cursor`): the walk starts again from the newest page, and after
 * `ALL_MESSAGES_RESTARTS` such restarts returns the messages it has. */
async function listAllMessages(token: string, chatId: string): Promise<Message[]> {
  let all: Message[] = [];
  let before: string | undefined;
  let restarts = 0;
  for (;;) {
    let page: MessagePage;
    try {
      page = await listMessages(token, chatId, { limit: ALL_MESSAGES_BATCH, before });
    } catch (error) {
      if (!before || !isInvalidCursor(error)) throw error;
      if (restarts >= ALL_MESSAGES_RESTARTS) return all;
      restarts += 1;
      all = [];
      before = undefined;
      continue;
    }
    all = before ? [...page.messages, ...all] : page.messages;
    if (!page.has_more || page.messages.length === 0) return all;
    before = page.messages[0].id;
  }
}

export const chatsApi = {
  createChat: (token: string, model = "auto") =>
    request<Chat>("/chats", token, {
      method: "POST",
      body: JSON.stringify({ model }),
    }),
  /** `waitForTitle`: a new chat's title, which the server waits a few seconds for (one read, no poll).
   * `signal`: the view the read is for, which stops it when it moves on. */
  getChat: (token: string, chatId: string, opts?: { waitForTitle?: boolean; signal?: AbortSignal }) =>
    request<Chat>(
      withQuery(apiPath`/chats/${chatId}`, { wait_for_title: opts?.waitForTitle || undefined }),
      token,
      opts?.signal ? { signal: opts.signal } : undefined,
    ),
  renameChat: (token: string, chatId: string, title: string) =>
    request<Chat>(apiPath`/chats/${chatId}`, token, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),
  setPin: (token: string, chatId: string, pinned: boolean) =>
    request<Chat>(apiPath`/chats/${chatId}/pin`, token, {
      method: "PATCH",
      body: JSON.stringify({ pinned }),
    }),
  setArchive: (token: string, chatId: string, archived: boolean) =>
    request<Chat>(apiPath`/chats/${chatId}/archive`, token, {
      method: "PATCH",
      body: JSON.stringify({ archived }),
    }),
  /** The user's Stop for the reply streaming over SSE in this chat (said before the stream
   * closes: one that only closes is a drop, which the server finishes and saves). */
  stopChatStream: (token: string, chatId: string, streamId: string, shownChars?: number) =>
    request<void>(apiPath`/chats/${chatId}/stream/stop`, token, {
      method: "POST",
      body: JSON.stringify({ stream_id: streamId, ...(shownChars == null ? {} : { shown_chars: shownChars }) }),
    }),
  deleteChat: (token: string, chatId: string) =>
    request<void>(apiPath`/chats/${chatId}`, token, { method: "DELETE" }),
  /** Archive, unarchive or delete up to 200 chats at once; `changed` is what the server did. */
  bulkChats: (token: string, action: "archive" | "unarchive" | "delete", chatIds: string[]) =>
    request<{ changed: string[] }>("/chats/bulk", token, {
      method: "POST",
      body: JSON.stringify({ action, chat_ids: chatIds }),
    }),
  archiveAllChats: (token: string) =>
    request<void>("/chats/archive-all", token, { method: "POST" }),
  /** Called only after the user confirmed it, and says so (`confirmedDelete`). */
  deleteAllChats: (token: string) => request<void>("/chats", token, confirmedDelete()),
  /** One request: the server keeps a chat that holds any message (a turn left mid-stream). */
  deleteChatIfEmpty: (token: string, chatId: string) =>
    shareEmptyChatCheck(chatId, () =>
      request<void>(withQuery(apiPath`/chats/${chatId}`, { if_empty: true }), token, { method: "DELETE" }),
    ),
  listChats: (token: string) => requestRevalidated<ChatList>(chatListPath(), token),
  /** The dated chats after the first page; `cursor` is the list's `next_cursor`. */
  listOlderChats: (token: string, cursor: string) =>
    request<ChatList>(chatListPath(cursor), token),
  /** Archived chats past the drawer's first page; `cursor` is `archived_next_cursor`. */
  listArchivedChats: (token: string, cursor: string) =>
    request<Page<Chat>>(withQuery("/chats/archived", { cursor }), token),
  /** The chats written in on each day of a month ("2026-11"), in the phone's zone. */
  chatCalendar: (token: string, month: string) =>
    request<ChatCalendar>(withQuery("/chats/calendar", { month, client_timezone: getDeviceTimezone() }), token),
  /** What a draft of the math keyboard comes to; nothing is sent to the chat. */
  calculate: (token: string, draft: string, init?: RequestInit) =>
    request<CalculatorAnswer>(
      "/math/calculate",
      token,
      { method: "POST", body: JSON.stringify({ draft }), ...init },
      true,
      CALCULATE_TIMEOUT_MS,
    ),
  turnStatus: (token: string, chatId: string, clientId: string, signal?: AbortSignal) =>
    request<{ state: "processing" | "completed" | "failed" | "cancelled" | "unknown"; messages: Message[] }>(
      apiPath`/chats/${chatId}/turns/${clientId}`, token, { signal },
    ),
  listMessages,
  listAllMessages,
  setMessageFeedback: (
    token: string,
    chatId: string,
    messageId: string,
    feedback: Feedback,
    /**
     * Only with a thumbs down: the reasons picked and the note, each sent only when it says
     * something. A down with neither keeps what the reply already has.
     */
    detail?: FeedbackDetail,
  ) => {
    const reasons = detail?.reasons?.length ? detail.reasons : undefined;
    const note = detail?.note?.trim() || undefined;
    return request<Message>(apiPath`/chats/${chatId}/messages/${messageId}/feedback`, token, {
      method: "PATCH",
      body: JSON.stringify({ feedback, ...(reasons && { reasons }), ...(note && { note }) }),
    });
  },
  updateMessageEmail: (
    token: string,
    chatId: string,
    messageId: string,
    draft: { place: number; to?: string; subject?: string; body: string },
  ) =>
    request<Message>(apiPath`/chats/${chatId}/messages/${messageId}/email`, token, {
      method: "PATCH",
      body: JSON.stringify({
        place: draft.place,
        to: draft.to ?? "",
        subject: draft.subject ?? "",
        body: draft.body,
      }),
    }),
};
