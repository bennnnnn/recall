import { useCallback, type MutableRefObject } from "react";

import type { LiveTalkSpeakEvent } from "@/features/speech/model/liveTalkEvents";

type SettledTurn = Extract<LiveTalkSpeakEvent, { type: "done" }>;

type Options = {
  /** The chat the call's turns are saved to. */
  turnChatIdRef: MutableRefObject<string | null>;
  newMessageCountRef: MutableRefObject<number>;
  onScrollToLatest: () => void;
  onFirstReply: (chatId?: string | null) => void;
  applyEvent: (event: LiveTalkSpeakEvent, turnId: string) => void;
};

/**
 * Settles a spoken turn the server has saved. The server saves it as the chat's own turn
 * (`chat.run_spoken_turn`), so the phone saves nothing: the saved rows (`turn_end`) replace the
 * live lines where they are, never moving an old turn below the next one, and the chat counts
 * them, scrolls and hears of its first reply (the title). Independent of the call's audio.
 */
export function useLiveTalkPersistence({
  turnChatIdRef, newMessageCountRef, onScrollToLatest, onFirstReply, applyEvent,
}: Options) {
  return useCallback(
    (settled: SettledTurn, turnId: string) => {
      applyEvent(settled, turnId);
      newMessageCountRef.current += Number(Boolean(settled.user_message)) + Number(Boolean(settled.assistant_message));
      onScrollToLatest();
      onFirstReply(turnChatIdRef.current);
    },
    [applyEvent, newMessageCountRef, onFirstReply, onScrollToLatest, turnChatIdRef],
  );
}
