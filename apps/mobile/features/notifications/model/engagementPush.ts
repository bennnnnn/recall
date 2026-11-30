import { holdPushedQuestion } from "@/features/notifications/model/pushedQuestion";
import { routeServerId } from "@/lib/serverId";

/**
 * The server's engagement pushes (`notifications.engagement`): an answer that finished after
 * the phone left, and the nudges back after a quiet spell. Each names only its kind and its
 * chat, and a follow-up's question, which goes in that chat's composer.
 */
const ENGAGEMENT_KINDS: ReadonlySet<string> = new Set(["answer_ready", "pick_up", "follow_up", "lesson"]);

type EngagementData = { kind?: unknown; chat_id?: unknown; question?: unknown };

/**
 * An engagement push: it is for a user away from the app, so one that lands while the app is
 * open (a reply finished while another chat was open) is not shown.
 */
export function isEngagementPush(data: EngagementData | undefined): boolean {
  return typeof data?.kind === "string" && ENGAGEMENT_KINDS.has(data.kind);
}

/** The chat an engagement push opens; null for any other push, or a chat id that is not one. */
function engagementChatId(data: EngagementData | undefined): string | null {
  if (!data || typeof data.kind !== "string" || !ENGAGEMENT_KINDS.has(data.kind)) return null;
  return routeServerId(typeof data.chat_id === "string" ? data.chat_id : undefined) ?? null;
}

/**
 * The chat to open for a tapped engagement push, with a follow-up's question held for its
 * composer (typed in, not sent); null when the push is no engagement push.
 */
export function openEngagementPush(data: EngagementData | undefined): string | null {
  const chatId = engagementChatId(data);
  if (chatId && data?.kind === "follow_up" && typeof data.question === "string") {
    holdPushedQuestion(chatId, data.question);
  }
  return chatId;
}
