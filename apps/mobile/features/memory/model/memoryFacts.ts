import type { Memory } from "@/features/memory/types";

export const MEMORY_TEXT_MAX_LENGTH = 4000;

/** The server owns the freshness stamp; editing changes the remembered text. */
export function stripMemoryAsOf(text: string): string {
  return text.trim().replace(/^As of \d{4}-\d{2}-\d{2}:\s*/i, "").trim();
}

/**
 * A lesson's progress line carries notes for the model after its first part
 * ('Learning X: reached Lesson 2, Limits (chat "…"). Covered: …'); the page shows that part.
 */
function withoutLessonBookkeeping(text: string): string {
  if (!/^Learning .+: reached Lesson \d+/.test(text)) return text;
  const cut = text.indexOf(' (chat "');
  return cut > 0 ? text.slice(0, cut) : text;
}

/**
 * A fact as the user reads it: the saved line is written about "User" for the model
 * ("User prefers brief replies"); the page shows it as a note ("Prefers brief replies").
 */
export function factDisplayText(text: string): string {
  const plain = withoutLessonBookkeeping(stripMemoryAsOf(text));
  const possessive = /^(?:the )?user['’]s\s+(.+)$/i.exec(plain);
  if (possessive) return `Your ${possessive[1]}`;
  const subject = /^(?:the )?user\s+(.+)$/i.exec(plain);
  if (!subject) return plain;
  return subject[1].charAt(0).toUpperCase() + subject[1].slice(1);
}

/**
 * Where a fact's "From" line goes: its chat, scrolled to the message that states it when
 * the server knows that message. None when the chat is gone (deleted chats clear the id).
 * It opens in the one chat screen, at the bottom of the stack (`router.dismissTo`), never a
 * second one over the memory page.
 */
export function memorySourceChatHref(
  fact: Pick<Memory, "source_chat_id" | "source_chat_title" | "source_message_id">,
): {
  pathname: "/";
  params: { chatId: string; highlightMessage?: string };
} | null {
  if (!fact.source_chat_id || !fact.source_chat_title) return null;
  return {
    pathname: "/",
    params: {
      chatId: fact.source_chat_id,
      ...(fact.source_message_id ? { highlightMessage: fact.source_message_id } : {}),
    },
  };
}
