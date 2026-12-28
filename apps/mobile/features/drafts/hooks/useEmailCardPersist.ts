import { useCallback, useEffect, useRef } from "react";

import { useAssistantMessageId } from "@/components/rich/messageScope";
import { useEmailDraftSave } from "@/features/drafts/context/emailDraftPersist";
import { fullEmailText, trimmedDraft } from "@/features/drafts/model/emailCompose";
import { registerEmailDraftFlusher } from "@/features/drafts/model/emailDraftFlush";
import type { EmailDraft } from "@/lib/richBlocks";
import { isServerId } from "@/lib/serverId";
import { useLatestRef } from "@/lib/latestRef";

const EMAIL_DRAFT_PERSIST_DEBOUNCE_MS = 600;

/** `stored` is the draft as the reply holds it, `currentDraft` as the card does. */
export function useEmailCardPersist(stored: EmailDraft, currentDraft: EmailDraft, editing: boolean) {
  const save = useEmailDraftSave();
  const messageId = useAssistantMessageId();
  const draftRef = useLatestRef(currentDraft);
  const storedText = fullEmailText(trimmedDraft(stored));
  const lastSentRef = useRef(storedText);
  const inFlightRef = useRef<Promise<boolean> | null>(null);

  const persistNow = useCallback(
    (draft: EmailDraft): Promise<boolean> => {
      draftRef.current = draft;
      if (!save || !messageId || !isServerId(messageId)) return Promise.resolve(true);
      if (inFlightRef.current) return inFlightRef.current;
      const saving = (async () => {
        // Include edits made while a previous request is pending. Flush must
        // await the server, not merely the debounce timer or a dirty flag.
        while (fullEmailText(draftRef.current) !== lastSentRef.current) {
          const next = draftRef.current;
          const text = fullEmailText(next);
          try {
            if (!await save(messageId, next, lastSentRef.current)) return false;
          } catch {
            return false;
          }
          lastSentRef.current = text;
        }
        return true;
      })();
      inFlightRef.current = saving;
      void saving.then(() => { inFlightRef.current = null; });
      return saving;
    },
    [save, messageId, draftRef],
  );

  // A card first drawn mid-stream held half its draft: unedited, it is not a change to save.
  useEffect(() => {
    if (!inFlightRef.current) lastSentRef.current = storedText;
  }, [storedText]);

  useEffect(() => {
    if (!editing) return;
    const timer = setTimeout(() => {
      void persistNow(draftRef.current);
    }, EMAIL_DRAFT_PERSIST_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [currentDraft.to, currentDraft.subject, currentDraft.body, editing, persistNow, draftRef]);

  useEffect(
    () =>
      registerEmailDraftFlusher(async () => {
        return persistNow(draftRef.current);
      }),
    [persistNow, draftRef],
  );

  useEffect(
    () => () => {
      void persistNow(draftRef.current);
    },
    [persistNow, draftRef],
  );

  return persistNow;
}
