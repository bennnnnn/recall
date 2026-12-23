import type { Message, SearchSource } from "@/lib/api";
import { parseSearchSources, searchSourcesFromField, stripSearchSourcesFromContent } from "@/lib/searchSources";

/** The day's usage a `done` reports (code-health audit NET-14). */
/** The day's usage after a turn; the messages (what a plan offers) when the server sends them. */
export type TurnUsage = {
  used_tokens: number;
  daily_limit: number;
  messages_used?: number;
  daily_messages?: number;
};

export type ChatWsPayload = {
  type: string;
  /** A token's text; on `answer_photo`, the saved reply with its photo, or null when none came. */
  content?: string | null;
  message?: string;
  message_id?: string;
  pending_message_id?: string;
  code?: string;
  phase?: string;
  /** Optional activity context for a `status` event (e.g. the search query). */
  detail?: string;
  /** On a `status` event: how long its phase had run when it was sent (`thinking`). */
  elapsed_ms?: number;
  /** On a `status` event (`composing`): "none" when the reply takes no emoji at any setting. */
  emoji?: string;
  reasoning?: string;
  final_content?: string;
  /** On `done`: the day's usage after the turn, for the quota nudge. */
  usage?: TurnUsage;
  search_sources?: SearchSource[];
  resolved_model?: string;
  completion?: string;
  /** On an `error`: whether the turn's user message is in the chat (Retry vs Regenerate). */
  user_message_saved?: boolean;
  /** On an `error`: the feature a `daily_limit` or `spend_cap` belongs to (`image_generation`). */
  feature?: string;
  /** Follow-up questions on a `related_prompts` event. The message field stays `related_prompts`. */
  prompts?: unknown;
  /** On `done`: a `title` event follows on this stream (a new chat's first reply). */
  title_pending?: boolean;
  /** On `done`: this turn's exchange is being named, on either transport (a later turn's too). */
  title_due?: boolean;
  /** On `done`: the reply's photo was still on its way; an `answer_photo` event follows. */
  photo_pending?: boolean;
  /** On `title`: the chat's new title, or null when none came in the server's wait. */
  title?: string | null;
};

const STOPPED_STREAM_DELTA_TYPES = new Set([
  "start",
  "token",
  "status",
  "reasoning",
  "stream_end",
]);

/** Late stream deltas after Stop must not mutate the committed partial bubble. */
export function shouldIgnoreStoppedStreamEvent(
  type: string,
  streaming: boolean,
): boolean {
  return !streaming && STOPPED_STREAM_DELTA_TYPES.has(type);
}

/**
 * `done` carries `search_sources` as JSON text today; ES-45 sends an array. Either reads the
 * same past this point. The day's usage
 * comes as the strings `used_tokens` and `daily_limit` (and `messages_used`, `daily_messages`),
 * read into `usage`.
 */
function wholeNumber(value: unknown): number | null {
  if (typeof value !== "string" && typeof value !== "number") return null;
  const number = typeof value === "number" ? value : Number(value.trim() || Number.NaN);
  return Number.isSafeInteger(number) && number >= 0 ? number : null;
}

function turnUsageFrom(
  usedTokens: unknown,
  dailyLimit: unknown,
  messagesUsed: unknown,
  dailyMessages: unknown,
): TurnUsage | null {
  const used = wholeNumber(usedTokens);
  const limit = wholeNumber(dailyLimit);
  if (used === null || limit === null || limit <= 0) return null;
  const messages = wholeNumber(messagesUsed);
  const allowance = wholeNumber(dailyMessages);
  return messages !== null && allowance !== null && allowance > 0
    ? { used_tokens: used, daily_limit: limit, messages_used: messages, daily_messages: allowance }
    : { used_tokens: used, daily_limit: limit };
}

function normalizeChatWsPayload(wire: Record<string, unknown>): ChatWsPayload {
  const {
    search_sources: sources,
    used_tokens: usedTokens,
    daily_limit: dailyLimit,
    messages_used: messagesUsed,
    daily_messages: dailyMessages,
    title_pending: titlePending,
    title_due: titleDue,
    photo_pending: photoPending,
    ...rest
  } = wire;
  const payload = rest as ChatWsPayload;
  const searchSources = searchSourcesFromField(sources);
  if (searchSources.length > 0) payload.search_sources = searchSources;
  if (titlePending === true || titlePending === "1") payload.title_pending = true;
  if (titleDue === true || titleDue === "1") payload.title_due = true;
  if (photoPending === true || photoPending === "1") payload.photo_pending = true;
  const usage = turnUsageFrom(usedTokens, dailyLimit, messagesUsed, dailyMessages);
  if (usage) payload.usage = usage;
  return payload;
}

export function parseChatWsPayload(raw: string): ChatWsPayload | null {
  let wire: unknown;
  try {
    wire = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!wire || typeof wire !== "object" || Array.isArray(wire)) return null;
  return normalizeChatWsPayload(wire as Record<string, unknown>);
}

function relatedPromptsFrom(value: unknown): string[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const prompts = value.filter(
    (item): item is string => typeof item === "string" && item.trim().length > 0,
  );
  return prompts.length > 0 ? prompts.slice(0, 3) : undefined;
}

/** The wire event is `{ type, message_id, prompts }`, not the message field name. */
export function relatedPromptsFromEvent(payload: ChatWsPayload): string[] | undefined {
  return relatedPromptsFrom(payload.prompts);
}

type DoneMergeInput = {
  finalId: string;
  clientMessageId?: string;
  messageId?: string;
  pendingMessageId?: string;
  /** The chat is named from this reply (`title_due`). */
  titleDue?: boolean;
  draftContent: string;
  finalContent?: string;
  search_sources?: SearchSource[];
  draftSearchSources?: SearchSource[];
  model?: string | null;
  /**
   * Local id given to the streaming bubble when the user stopped generation
   * (e.g. `streamed-<ts>`). When the server's `done` arrives after a stop,
   * we reconcile that bubble in place (picking up the authoritative
   * `final_content` + real `message_id`) instead of appending a duplicate.
   * If non-null and the id is no longer present, the `done` is dropped.
   */
  stoppedStreamedId?: string | null;
  generationStopped?: boolean;
  /**
   * The server saved the reply as the user stopped it (`completion: user_stop`):
   * `final_content` is the text this phone drew, made safe, never longer.
   */
  savedAsStopped?: boolean;
  /** How the server saved the reply: cut off (`interrupted`) or stopped (`user_stop`). */
  completion?: Message["completion"];
};

/** The saved reply's ending, so its bubble can say it was cut off (and offer Continue). */
function endingOf(input: DoneMergeInput): Pick<Message, "completion"> {
  return input.completion ? { completion: input.completion } : {};
}

/** A reply still saving at `done`: the id its save is confirmed by, and whether the chat is
 * named from it (`title_due`), which that confirmation waits for. */
function savingFields(input: DoneMergeInput): Pick<Message, "pendingSaveId" | "titleDue"> {
  if (input.messageId) return {};
  const pendingSaveId = input.clientMessageId ?? input.pendingMessageId ?? input.finalId;
  return input.titleDue ? { pendingSaveId, titleDue: true } : { pendingSaveId };
}

/** Pure merge for the WebSocket `done` event — used by useChat and unit tests. */
export function mergeDoneIntoMessages(
  prev: Message[],
  input: DoneMergeInput,
): Message[] {
  const {
    finalId,
    messageId,
    draftContent,
    finalContent,
    search_sources,
    draftSearchSources,
    model,
    stoppedStreamedId,
    generationStopped,
    savedAsStopped,
  } = input;

  // The saved reply is on screen already (a read brought it first): its stand-in goes, so it never shows twice.
  if (messageId && prev.some((m) => m.id === messageId)) {
    const rest = prev.filter((m) => m.id !== "streaming" && m.id !== stoppedStreamedId);
    return rest.length === prev.length ? prev : rest;
  }

  if (prev.some((m) => m.id === "streaming")) {
    if (!messageId && !(finalContent ?? draftContent).trim()) {
      return prev.filter((m) => m.id !== "streaming");
    }
    return prev.map((m) =>
      m.id === "streaming"
        ? {
            ...m,
            id: finalId,
            ...(input.clientMessageId ? { client_message_id: input.clientMessageId } : {}),
            ...savingFields(input),
            renderKey: m.renderKey,
            content: stripSearchSourcesFromContent(
              finalContent ?? (draftContent || m.content),
            ),
            search_sources:
              search_sources ??
              draftSearchSources ??
              parseSearchSources(finalContent ?? draftContent ?? m.content),
            model: model ?? m.model,
            generationStopped: m.generationStopped || generationStopped,
            ...endingOf(input),
          }
        : m,
    );
  }

  // Only a server-confirmed stop may replace the text the user saw at Stop.
  // A reply that finished anyway can contain an unseen tail or cards.
  if (stoppedStreamedId) {
    const stopped = prev.find((m) => m.id === stoppedStreamedId);
    if (!stopped) {
      // Bubble is gone (chat switched / new send) — drop the late done.
      return prev;
    }
    const kept = savedAsStopped ? (finalContent ?? stopped.content) : stopped.content;
    const content = stripSearchSourcesFromContent(kept);
    if (!messageId && !content.trim()) {
      return prev.filter((m) => m.id !== stoppedStreamedId);
    }
    return prev.map((m) =>
      m.id === stoppedStreamedId
        ? {
            ...m,
            id: finalId,
            content,
            ...(input.clientMessageId ? { client_message_id: input.clientMessageId } : {}),
            ...(input.pendingMessageId || input.titleDue ? savingFields(input) : {}),
            search_sources: m.search_sources ?? parseSearchSources(kept),
            model: model ?? m.model,
            generationStopped: m.generationStopped || generationStopped,
            completion: "user_stop" as const, // stopped by the user: never "cut off"
          }
        : m,
    );
  }

  const next = [...prev];
  const content = stripSearchSourcesFromContent(finalContent ?? draftContent);
  if (!content.trim()) {
    return next;
  }
  return [
    ...next,
    {
      id: finalId,
      role: "assistant" as const,
      content,
      model: model ?? null,
      search_sources: search_sources ?? parseSearchSources(content),
      created_at: new Date().toISOString(),
      generationStopped,
      ...endingOf(input),
    },
  ];
}

/** The saved reply's photo is still on its way (`done` said `photo_pending`): its placeholder
 * shows until `until`, or until the photo comes (`applyAnswerPhoto`). */
export function markPhotoPending(
  messages: Message[],
  messageId: string | undefined,
  until: number | undefined,
): Message[] {
  if (!messageId || until === undefined) return messages;
  return messages.map((m) => (m.id === messageId ? { ...m, photo_pending_until: until } : m));
}

/**
 * A reply's photo that came after it (`answer_photo`): `content` is the saved reply with the
 * photo above its text, or null when none came. Either way the placeholder goes.
 */
export function applyAnswerPhoto(messages: Message[], messageId: string, content: string | null): Message[] {
  if (!messages.some((m) => m.id === messageId)) return messages;
  return messages.map((m) =>
    m.id === messageId
      ? {
          ...m,
          content: content === null ? m.content : stripSearchSourcesFromContent(content),
          photo_pending_until: undefined,
        }
      : m,
  );
}

/**
 * Attach follow-up questions from the event that arrives after `done`. The server sends one
 * for every saved reply; an empty list (`[]`) records that none come, so the reply is no
 * longer waiting for them (`replySettling`).
 */
export function applyRelatedPrompts(
  messages: Message[],
  messageId: string,
  prompts: string[],
): Message[] {
  if (!messageId) return messages;
  let changed = false;
  const next = messages.map((message) => {
    if (message.id !== messageId) return message;
    changed = true;
    return { ...message, related_prompts: prompts };
  });
  return changed ? next : messages;
}

/** Apply resolved model to the in-flight streaming bubble as soon as stream_end arrives. */
export function applyStreamEndModel(
  messages: Message[],
  model: string | undefined,
): Message[] {
  if (!model) return messages;
  return messages.map((m) =>
    m.id === "streaming" ? { ...m, model } : m,
  );
}

export function buildDoneMergeInput(
  payload: ChatWsPayload,
  draft: { content: string; search_sources?: SearchSource[] } | null,
  now = Date.now(),
  stoppedStreamedId: string | null = null,
): DoneMergeInput {
  const finalContent =
    typeof payload.final_content === "string" ? payload.final_content : undefined;
  const completion = payload.completion;
  return {
    finalId: payload.message_id ?? `streamed-${now}`,
    messageId: payload.message_id,
    pendingMessageId: payload.pending_message_id,
    titleDue: payload.title_due === true,
    draftContent: draft?.content ?? "",
    finalContent,
    search_sources: payload.search_sources,
    draftSearchSources: draft?.search_sources,
    model: payload.resolved_model ?? null,
    stoppedStreamedId,
    generationStopped: completion === "interrupted" || completion === "user_stop",
    savedAsStopped: completion === "user_stop",
    completion: completion === "interrupted" || completion === "user_stop" ? completion : null,
  };
}
