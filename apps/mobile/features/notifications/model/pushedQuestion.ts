import { getSessionGeneration } from "@/lib/auth/session";
import { createListenerSet } from "@/lib/listenerSet";

/**
 * The follow-up question a "Want to know more?" push carried, waiting for its chat's
 * composer: tapping the push opens the chat with the question typed in, not sent. Kept for
 * the account session it came in; the chat takes it once (`takePushedQuestion`).
 */
type Held = { chatId: string; question: string; session: number };
let held: Held | null = null;
const listeners = createListenerSet();

export function holdPushedQuestion(chatId: string, question: string): void {
  const text = question.trim();
  if (!text) return;
  held = { chatId, question: text, session: getSessionGeneration() };
  listeners.emit();
}

/** The question for this chat's composer, handed over once; null for any other chat. */
export function takePushedQuestion(chatId: string): string | null {
  if (held?.session !== getSessionGeneration()) held = null;
  if (!held || held.chatId !== chatId) return null;
  const { question } = held;
  held = null;
  return question;
}

export function subscribePushedQuestion(listener: () => void): () => void {
  return listeners.subscribe(listener);
}
