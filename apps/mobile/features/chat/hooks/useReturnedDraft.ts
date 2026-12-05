import { useCallback, useEffect, useLayoutEffect, useState } from "react";

import type { ComposerSendDraft } from "@/features/chat/model/sendLogic";

/** Where the chat's turn hands a returned draft: made before the composer is (`useChat` takes
 * `forward`), and bound to it once the render commits (`useReturnedDraft`). */
export type DraftReturnSlot = {
  forward: (draft: ComposerSendDraft) => void;
  bind: (target: (draft: ComposerSendDraft) => void) => void;
};

export function useDraftReturnSlot(): DraftReturnSlot {
  const [slot] = useState<DraftReturnSlot>(() => {
    let target: (draft: ComposerSendDraft) => void = () => {};
    return {
      forward: (draft) => target(draft),
      bind: (next) => {
        target = next;
      },
    };
  });
  return slot;
}

/**
 * A send the server refused before saving it, for a reason Retry cannot mend (the day's limit,
 * a spend cap, a picture's cap or wording): its text goes back into the composer once the turn
 * has settled, so the message is never lost and never looks sent (review, 2026-12-04: a
 * refused message stayed as a bubble with no reply, and its text was gone). While the
 * composer holds newer text or a file it is kept, and comes back once that is sent or
 * cleared (`restore` says why it waits; review of #2835). Another chat opened meanwhile
 * sends it to that chat's own composer slot, as a failed send's text goes (review of #2835).
 */
export function useReturnedDraft({
  slot,
  chatId,
  settled,
  typing,
  composer,
}: {
  slot: DraftReturnSlot;
  chatId: string | null;
  /** No turn in flight: the composer takes a draft only then. */
  settled: boolean;
  /** The composer holds text: a held draft is offered again when this changes. */
  typing: boolean;
  /** The composer: takes a draft now, or keeps it in its own chat's slot (`useChatSend`). */
  composer: {
    restoreComposerDraft: (draft: ComposerSendDraft) => boolean;
    stashComposerDraft: (chatId: string | null, draft: ComposerSendDraft) => void;
  };
}) {
  const { restoreComposerDraft: restore, stashComposerDraft: stash } = composer;
  const [returned, setReturned] = useState<{ chatId: string | null; draft: ComposerSendDraft } | null>(null);

  const onDraftReturned = useCallback((draft: ComposerSendDraft) => {
    setReturned({ chatId, draft });
  }, [chatId]);
  useLayoutEffect(() => {
    slot.bind(onDraftReturned);
  });

  useEffect(() => {
    if (!returned) return;
    if (returned.chatId !== chatId) {
      stash(returned.chatId, returned.draft);
      setReturned(null);
      return;
    }
    if (!settled) return;
    if (restore(returned.draft)) setReturned(null);
    // `typing` only asks again: newer text sent or cleared, the composer takes it.
  }, [returned, chatId, settled, typing, restore, stash]);

  return onDraftReturned;
}
