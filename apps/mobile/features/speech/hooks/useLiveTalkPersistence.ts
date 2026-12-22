import { useCallback, type MutableRefObject } from "react";

import type { LiveTalkSpeakEvent } from "@/features/speech/model/liveTalkEvents";

type SettledTurn = Extract<LiveTalkSpeakEvent, { type: "done" }>;

type Options = {
  newMessageCountRef: MutableRefObject<number>;
  onScrollToLatest: () => void;
  onFirstReply: (chatId?: string | null, userText?: string) => void;
  /** False when the turn's chat is not the one on screen: the edit waits for it. */
  applyEvent: (event: LiveTalkSpeakEvent, turnId: string, chatId: string) => boolean | void;
};

/**
 * Settles a spoken turn the server has saved. The server saves it as the chat's own turn
 * (`chat.run_spoken_turn`), so the phone saves nothing: the saved rows (`turn_end`) replace the
 * live lines where they are, never moving an old turn below the next one, and the chat counts
 * them, scrolls and hears of its first reply (the title). A turn that ends after the user
 * opened another chat waits for its own chat and moves nothing on screen. Independent of the
 * call's audio.
 */
export function useLiveTalkPersistence({
  newMessageCountRef, onScrollToLatest, onFirstReply, applyEvent,
}: Options) {
  return useCallback(
    (settled: SettledTurn, turnId: string, chatId: string) => {
      if (applyEvent(settled, turnId, chatId) !== false) {
        newMessageCountRef.current += Number(Boolean(settled.user_message)) + Number(Boolean(settled.assistant_message));
        onScrollToLatest();
      }
      onFirstReply(chatId, settled.user_message?.content);
    },
    [applyEvent, newMessageCountRef, onFirstReply, onScrollToLatest],
  );
}
