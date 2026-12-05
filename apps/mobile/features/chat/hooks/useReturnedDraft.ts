import { useCallback, useEffect, useState } from "react";

import type { ComposerSendDraft } from "@/features/chat/model/sendLogic";

/**
 * A send the server refused before saving it, for a reason Retry cannot mend (the day's limit,
 * a spend cap, a picture's cap or wording): its text goes back into the composer once the turn
 * has settled, so the message is never lost and never looks sent (review, 2026-12-04: a
 * refused message stayed as a bubble with no reply, and its text was gone). Another chat
 * opened meanwhile drops it: it was that chat's.
 */
export function useReturnedDraft({
  chatId,
  settled,
  restore,
}: {
  chatId: string | null;
  /** No turn in flight: the composer takes a draft only then. */
  settled: boolean;
  restore: (draft: ComposerSendDraft) => boolean;
}) {
  const [returned, setReturned] = useState<{ chatId: string | null; draft: ComposerSendDraft } | null>(null);

  const onDraftReturned = useCallback((draft: ComposerSendDraft) => {
    setReturned({ chatId, draft });
  }, [chatId]);

  useEffect(() => {
    if (!returned) return;
    if (returned.chatId !== chatId) {
      setReturned(null);
      return;
    }
    if (!settled) return;
    restore(returned.draft);
    setReturned(null);
  }, [returned, chatId, settled, restore]);

  return onDraftReturned;
}
