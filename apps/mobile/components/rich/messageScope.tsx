import { createContext, useContext, type ReactNode } from "react";

/**
 * Which assistant reply a rich block is drawn in: an email draft saves to it, and a moving
 * figure remembers by it that it played through. Outside a chat (a shared transcript, a
 * test) there is none.
 */
const AssistantMessageIdContext = createContext<string | null>(null);

export function AssistantMessageScope({ messageId, children }: { messageId: string; children: ReactNode }) {
  return <AssistantMessageIdContext.Provider value={messageId}>{children}</AssistantMessageIdContext.Provider>;
}

export function useAssistantMessageId(): string | null {
  return useContext(AssistantMessageIdContext);
}
