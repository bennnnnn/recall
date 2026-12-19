import { shouldBlockSend } from "@/features/chat/model/sendLogic";

/** "offline" and "streaming" tell the user why; "blocked" is silent. */
type SendGuardVerdict = "send" | "blocked" | "offline" | "streaming";

type SendGuardInput = {
  sendInFlight: boolean;
  /** Nothing of the routed chat is on screen yet; a painted cached page is enough to send on. */
  chatLoading: boolean;
  chatId: string | null;
  routeChatId?: string;
  isOffline: boolean;
  streaming: boolean;
  text: string;
  hasAttachment: boolean;
  token: string | null;
  creating: boolean;
  /** A picked file is still being prepared; sending now would leave it behind. */
  attachPicking: boolean;
  /** The day's limit is reached (any plan by a refusal, Free by its count): the banner says so, and on Free offers the plans. */
  quotaBlocked?: boolean;
};

/** Whether a tap on Send may start a turn. */
export function canSend(input: SendGuardInput): SendGuardVerdict {
  // A send still preparing, or a routed chat with nothing on screen yet.
  if (
    input.sendInFlight || input.chatLoading ||
    (input.routeChatId != null && input.routeChatId !== input.chatId)
  ) return "blocked";
  if (input.isOffline) return "offline";
  if (input.quotaBlocked) return "blocked";
  if (input.streaming && (input.text || input.hasAttachment)) return "streaming";
  return shouldBlockSend(input) ? "blocked" : "send";
}

/**
 * A refusal that passes by itself: a send under way, the chat's page loading or being made, a
 * file being picked, a reply streaming, or the connection down. A message that waited offline
 * keeps waiting through one (`useSendWaiting`); any other refusal is final.
 */
export function refusalPasses(input: SendGuardInput): boolean {
  return (
    input.sendInFlight || input.chatLoading || input.creating || input.attachPicking ||
    input.streaming || input.isOffline ||
    (input.routeChatId != null && input.routeChatId !== input.chatId)
  );
}
