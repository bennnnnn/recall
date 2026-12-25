import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import type { ComposerSendDraft, RejectedSend } from "@/features/chat/model/sendLogic";
import { resolveChatError, type ResolvedChatError } from "@/features/chat/model/errorMessage";
import { forgetChatIfGone } from "@/features/chat/model/chatGone";
import { api } from "@/lib/api";
import { CONSENT_REQUIRED_CODE } from "@/lib/api/consentRefusal";
import { getSessionGeneration } from "@/lib/auth/session";
import { useLatestRef } from "@/lib/latestRef";

/** The stream's code for a turn whose chat, or whose message to answer, the server has not. */
const NOT_FOUND_CODE = "not_found";

/**
 * A turn refused as not found: its chat may be gone (deleted on another device), or only the
 * message a regenerate answers. The chat is read to tell them apart; a gone one goes
 * (`forgetChatIfGone`), and the screen gives way to New chat.
 */
async function checkChatGone(token: string, chatId: string): Promise<void> {
  const session = getSessionGeneration();
  try {
    await api.getChat(token, chatId);
  } catch (error) {
    if (session === getSessionGeneration()) forgetChatIfGone(chatId, error);
  }
}

/** An error as the server sent it: its words follow the plan as it is now (`useChatErrorHandlers`). */
type RawChatError = { message: string; code?: string };

export function useChatErrorHandlers(isPaid: boolean, open?: { token: string | null; chatId: string | null }) {
  const { t } = useTranslation();
  // The server's error, resolved on each render: a refusal re-reads a stale plan, and the
  // banner's words and its upgrade offer follow the plan read (a lapsed Pro read "resets at…"
  // with no way to upgrade, 2026-12-04).
  const [raw, setRaw] = useState<RawChatError | null>(null);
  const chatError = useMemo(
    () => (raw ? resolveChatError({ ...raw, isPaid, t }) : null),
    [raw, isPaid, t],
  );
  const openRef = useLatestRef(open);
  // An error is its chat's: one left up when another chat opens was worded for it, and its
  // Regenerate redid the new chat's last answer (review, 2026-12-04). The day's limits stay
  // in force without it (`useQuotaNudge` keeps them).
  const openChatId = open?.chatId ?? null;
  useEffect(() => {
    setRaw(null);
  }, [openChatId]);
  // An upgrade answers an error that offered it: read again as a paid plan's, "You've made
  // all of today's pictures" would be false for a new Pro (review of #2835).
  // The error as it was worded before this render's plan: the paid plan's words offer nothing.
  const before = useRef({ isPaid, offeredUpgrade: chatError?.kind === "quota" });
  useEffect(() => {
    if (isPaid && !before.current.isPaid && before.current.offeredUpgrade) setRaw(null);
    before.current = { isPaid, offeredUpgrade: chatError?.kind === "quota" };
  }, [isPaid, chatError]);

  const handleChatError = useCallback(
    (message: string, code?: string, cause?: string) => {
      // No consent to outside AI: the consent screen says so (`notifyConsentRequired`). A banner
      // showed the server's English under it, in every language, and stayed after agreeing.
      if (code === CONSENT_REQUIRED_CODE) return;
      setRaw({ message, code });
      const { token, chatId } = openRef.current ?? {};
      // An unsaved send is reported as its retry; `cause` is the server's own code.
      if ((cause ?? code) === NOT_FOUND_CODE && token && chatId) void checkChatGone(token, chatId);
    },
    [openRef],
  );

  const handleStreamBusy = useCallback(() => {
    setRaw({ message: "", code: "busy" });
  }, []);

  const dismissChatError = useCallback(() => setRaw(null), []);
  /** "Still generating — tap Stop" is over once the reply's text is all in. */
  const dismissBusyNotice = useCallback(() => {
    setRaw((current) => (current?.code === "busy" ? null : current));
  }, []);
  const handleRejectedSendChange = useCallback((reason: "send_rejected" | "attachment_rejected" | null) => {
    if (reason) handleChatError("", reason);
    else setRaw((current) => current?.code === "send_rejected" || current?.code === "attachment_rejected" ? null : current);
  }, [handleChatError]);

  return {
    chatError,
    handleChatError,
    handleStreamBusy,
    dismissChatError,
    dismissBusyNotice,
    handleRejectedSendChange,
  };
}

/**
 * Keep unsaved-send recovery separate from regeneration of a saved reply. A regenerate
 * redoes the chat's latest reply on the server: on a window paged back from it the card's
 * Regenerate first brings the latest page back (`toLatest`) and stays, so the tap that
 * regenerates is made at the reply it redoes, as the reply's own Regenerate is.
 */
export function useChatErrorRecovery({
  error, blocked, dismiss, retryRejectedSend, restoreRejectedAttachmentDraft,
  restoreComposerDraft, regenerate, selectedModel, toLatest, pagedBack, viewNow,
}: {
  error: ResolvedChatError | null;
  blocked: boolean;
  dismiss: () => void;
  retryRejectedSend: () => Promise<boolean>;
  restoreRejectedAttachmentDraft: (restore: (draft: ComposerSendDraft) => boolean) => boolean;
  restoreComposerDraft: (draft: ComposerSendDraft) => boolean;
  regenerate: (model: string) => unknown;
  selectedModel: string;
  /** Shows the chat's newest message, as the composer's own send does first. */
  toLatest: () => Promise<unknown>;
  /** The window ends short of the chat's latest reply. */
  pagedBack: boolean;
  /** Whether the view open now is still the one open later. */
  viewNow: () => () => boolean;
}) {
  return useCallback(() => {
    if (blocked) return;
    if (error?.kind === "attachment_rejected") {
      if (restoreRejectedAttachmentDraft(restoreComposerDraft)) dismiss();
      return;
    }
    if (error?.kind === "send_rejected") {
      dismiss();
      // An old window still being opened would take the retried turn off the screen.
      const here = viewNow();
      // Left meanwhile, the message stays refused, and its card shows with its chat again.
      void toLatest().then(() => here() && retryRejectedSend());
      return;
    }
    if (error?.kind === "generic") {
      if (pagedBack) return void toLatest();
      dismiss();
      void regenerate(selectedModel);
    }
  }, [blocked, error?.kind, dismiss, retryRejectedSend, restoreRejectedAttachmentDraft,
    restoreComposerDraft, regenerate, selectedModel, toLatest, pagedBack, viewNow]);
}

type StreamLifecycleParams = {
  streamActive: boolean;
  /** The reply's text is all in (`stream_end`) and only its save is left. */
  replySaving: boolean;
  dismissChatError: () => void;
  dismissBusyNotice: () => void;
  /** The open chat's oldest unsent, refused message (none: null), and the handler that shows or
   * clears its banner, once no turn is under way. Its identity counts: another chat's has the
   * same reason (review of #2835). */
  rejected?: RejectedSend | null;
  onRejectedSendChange?: (reason: RejectedSend["reason"] | null) => void;
};

/** Clear the inline error once a reply starts streaming, and the busy notice once only its save is
 * left; show a refused unsent message's banner once the turn is over. */
export function useChatStreamLifecycle({
  streamActive,
  replySaving,
  dismissChatError,
  dismissBusyNotice,
  rejected = null,
  onRejectedSendChange,
}: StreamLifecycleParams) {
  useEffect(() => {
    if (!streamActive) onRejectedSendChange?.(rejected?.reason ?? null);
  }, [streamActive, rejected, onRejectedSendChange]);

  useEffect(() => {
    if (streamActive) dismissChatError();
  }, [streamActive, dismissChatError]);

  // Its Stop would cut the save short and mark a whole reply stopped.
  useEffect(() => {
    if (replySaving) dismissBusyNotice();
  }, [replySaving, dismissBusyNotice]);
}
