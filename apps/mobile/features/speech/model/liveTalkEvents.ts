import type { Message } from "@/lib/api/types";

export type LiveTalkSpeakEvent =
  /** The user's words: so far, while they speak, then all of them. */
  | { type: "user"; text: string }
  /** Those words so far were never sent as a turn: their line goes. */
  | { type: "unsaid" }
  /** The reply's words so far, as its voice is sent a sentence at a time. */
  | { type: "assistant"; text: string }
  /** The turn's saved rows: they take the place of the lines shown while it ran. */
  | { type: "done"; user_message: Message | null; assistant_message: Message | null };

function liveTalkLocalIds(turnId: string): { user: string; assistant: string } {
  return {
    user: `local-live-user-${turnId}`,
    assistant: `local-live-assistant-${turnId}`,
  };
}

/** A new row goes last, or just above the row `beforeId` names when it is there. */
function upsertLiveTalkMessage(
  messages: Message[],
  id: string,
  role: "user" | "assistant",
  content: string,
  model: string | null,
  beforeId?: string,
): Message[] {
  const index = messages.findIndex((row) => row.id === id);
  if (index >= 0) {
    const next = messages.slice();
    next[index] = { ...next[index], content };
    return next;
  }
  const row: Message = { id, role, content, model, created_at: new Date().toISOString() };
  const before = beforeId ? messages.findIndex((existing) => existing.id === beforeId) : -1;
  if (before < 0) return [...messages, row];
  return [...messages.slice(0, before), row, ...messages.slice(before)];
}

export function applyLiveTalkChatEvent(
  messages: Message[],
  turnId: string,
  event: LiveTalkSpeakEvent,
): Message[] {
  const ids = liveTalkLocalIds(turnId);
  if (event.type === "user" && event.text.trim()) {
    // The user's line is transcribed beside the reply and often lands after it: it goes
    // above the reply it prompted, never below it.
    return upsertLiveTalkMessage(messages, ids.user, "user", event.text, null, ids.assistant);
  }
  if (event.type === "assistant" && event.text.trim()) {
    return upsertLiveTalkMessage(messages, ids.assistant, "assistant", event.text, null);
  }
  if (event.type === "unsaid") {
    return messages.some((row) => row.id === ids.user) ? messages.filter((row) => row.id !== ids.user) : messages;
  }
  if (event.type !== "done") return messages;
  // A late persistence response must replace its placeholders where they
  // already are, not move an old turn below the next live utterance.
  if (!event.user_message && !event.assistant_message) return messages;
  // A saved row the page already brought replaces nothing: its placeholder goes instead of
  // standing as a second copy of it (review of #3193).
  const onPage = new Set(messages.map((row) => row.id));
  const swap = (row: Message, saved: Message | null | undefined) =>
    !saved ? [row] : onPage.has(saved.id) ? [] : [saved];
  const placed = messages.flatMap((row) => {
    if (row.id === ids.user) return swap(row, event.user_message);
    if (row.id === ids.assistant) return swap(row, event.assistant_message);
    return [row];
  });
  // A reply no voice was sent for (stopped before its first clip, nothing to say aloud) had no
  // placeholder: it goes right after its user line. A turn this thread does not show stays out.
  const reply = event.assistant_message;
  if (!reply || placed.some((row) => row.id === reply.id)) return placed;
  const userAt = placed.findIndex((row) => row.id === (event.user_message?.id ?? ids.user));
  if (userAt < 0) return placed;
  return [...placed.slice(0, userAt + 1), reply, ...placed.slice(userAt + 1)];
}
