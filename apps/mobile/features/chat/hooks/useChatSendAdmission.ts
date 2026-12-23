import { randomUUID } from "expo-crypto";
import { onAppEvent } from "@/lib/appEvents";
import { COMPOSER_NEW_THREAD_KEY } from "@/features/chat/model/composerThreadDraft";
import { useCallback, useLayoutEffect, useRef, type MutableRefObject } from "react";

import type { PendingAttachment } from "@/features/attachments/model/attachments";
import type { useChatSendRoute } from "@/features/chat/hooks/useChatSendRoute";
import type { usePaintUserTurn } from "@/features/chat/hooks/usePaintUserTurn";
import type { SendTurn, useRestoreFailedSend } from "@/features/chat/hooks/useRestoreFailedSend";
import { canSend, refusalPasses } from "@/features/chat/model/sendGuards";
import { queryNeedsClientGeo } from "@/features/chat/model/resolveClientGeoForQuery";
import { getSessionGeneration } from "@/lib/auth/session";
import { notifyWarning, tap } from "@/lib/haptics";
import { notifyOfflineSendBlocked } from "@/lib/offlineSendFeedback";
import type { OfflineQueued } from "@/features/chat/hooks/useOfflineRetry";
import { reportFailure } from "@/lib/sentry";

type SendLineOptions = {
  /** A tapped line sends itself; the composer's half-written text and file stay put. */
  leaveComposer?: boolean;
  /** A message that waited offline (`SendTurn.waited`): it leaves the composer as a tapped line
   * does, and its words come back as a composer send's do. */
  waited?: boolean;
  offlineId?: string;
  /** Called, and nothing else done, when the refusal passes by itself (`refusalPasses`). */
  onBusy?: () => void;
};

type Options = {
  session: number;
  viewRef: MutableRefObject<{ version: number }>;
  mounted: () => boolean;
  editRevision: MutableRefObject<number>;
  attachmentRevision: MutableRefObject<number>;
  inputRef: MutableRefObject<string>;
  getThreadKey: () => string;
  pendingAttachmentRef: MutableRefObject<PendingAttachment | null>;
  sendInFlightRef: MutableRefObject<boolean>;
  creatingRef: MutableRefObject<boolean>;
  attachPickInFlightRef: MutableRefObject<boolean>;
  token: string | null;
  chatId: string | null;
  routeChatId?: string;
  chatLoading: boolean;
  isOffline: boolean;
  quotaBlocked: boolean;
  streaming: boolean;
  onStreamBusy?: () => void;
  onOfflineBlocked?: (retry?: () => void) => void;
  /** A message sent offline waits in the thread (`useOfflineRetry`) instead of the composer. */
  onOfflineQueued?: (queued: OfflineQueued) => boolean;
  beforeSend?: () => Promise<void>;
  clearComposer: ReturnType<typeof usePaintUserTurn>["clearComposer"];
  paintUserTurn: ReturnType<typeof usePaintUserTurn>["paintUserTurn"];
  routeSend: ReturnType<typeof useChatSendRoute>;
  restoreFailedSend: ReturnType<typeof useRestoreFailedSend>;
  setSendPhase: (phase: "preparing" | "locating" | "uploading") => void;
};

type Preparation = Pick<Options,
  "beforeSend" | "clearComposer" | "sendInFlightRef" | "setSendPhase" |
  "restoreFailedSend" | "paintUserTurn" | "routeSend"
>;

/** A frozen send waits for its page, then paints once before turn routing starts. */
async function prepareAdmittedSend(turn: SendTurn, tappedAt: number, version: number, p: Preparation): Promise<boolean> {
  // Clear at the tap, so anything typed while the page loads is the next draft.
  const clearedAtTap = Boolean(p.beforeSend) && !turn.leavesComposer && !turn.waited;
  if (p.beforeSend) {
    if (clearedAtTap) p.clearComposer();
    p.sendInFlightRef.current = true;
    p.setSendPhase("preparing");
    // A resumed offline send has already left the waiting slot. Its page
    // read may discover deletion before the turn reducer owns the draft.
    let deleted = false;
    const stop = onAppEvent("chatsDeleted", ({ chatIds }) => {
      if (turn.threadKey !== COMPOSER_NEW_THREAD_KEY && (chatIds === "all" || chatIds.includes(turn.threadKey))) {
        deleted = true;
      }
    });
    try {
      await p.beforeSend();
    } catch (error) {
      // A failed newest-page read says so itself; the send still goes on.
      reportFailure("chat_page", error);
    } finally {
      stop();
      if (turn.isCurrentView() && turn.isCurrentSend()) p.sendInFlightRef.current = false;
    }
    if (deleted || !turn.isCurrentView() || !turn.isCurrentSend()) {
      // Cleared at the tap, its words exist nowhere else: like a waited message, they join
      // whatever New chat holds (review of #3190).
      const draft = deleted ? { ...turn, threadKey: COMPOSER_NEW_THREAD_KEY, waited: true } : turn;
      p.restoreFailedSend(draft, `local-${tappedAt}`, turn.attachment);
      return false;
    }
  }
  p.sendInFlightRef.current = true;
  p.setSendPhase(queryNeedsClientGeo(turn.text) ? "locating" : turn.attachment ? "uploading" : "preparing");
  const painted = p.paintUserTurn(
    turn.text, turn.attachment, tappedAt, composerOnPaint(turn, clearedAtTap),
  );
  await p.routeSend({ ...turn, ...painted, version });
  return true;
}

/** What painting does to the composer. A message that waited offline goes out by itself, maybe
 * while the next one is being typed: it never puts that keyboard down. */
function composerOnPaint(turn: SendTurn, clearedAtTap: boolean): "leave" | "cleared" | "clear" {
  if (turn.leavesComposer) return "leave";
  return clearedAtTap || turn.waited ? "cleared" : "clear";
}

/** A message that waited offline, refused before it showed: its words go back to its own chat's
 * draft, and no bubble, count or busy state of a send is touched. */
function waitedTurn(text: string, threadKey: string, isCurrentSession: () => boolean): SendTurn {
  return {
    text, composerText: text, attachment: null, threadKey, isCurrentSession, waited: true,
    isCurrentView: () => false, isCurrentSend: () => false,
  };
}

/** Owns tap admission, the frozen draft, send-attempt ownership and offline retry. */
export function useChatSendAdmission({
  session, viewRef, mounted, inputRef, editRevision, attachmentRevision, getThreadKey, pendingAttachmentRef, sendInFlightRef,
  creatingRef, attachPickInFlightRef, token, chatId, routeChatId, chatLoading, isOffline,
  quotaBlocked, streaming, onStreamBusy, onOfflineBlocked, onOfflineQueued, beforeSend, clearComposer,
  paintUserTurn, routeSend, restoreFailedSend, setSendPhase,
}: Options) {
  const sendAttemptRef = useRef(0);
  const retrySend = useRef<(text?: string, options?: SendLineOptions) => Promise<boolean>>(async () => false);
  // False means refused before painting; a painted send is accepted even if its transport later refuses it.
  const handleSend = useCallback(async (overrideText?: string, options?: SendLineOptions): Promise<boolean> => {
    const tappedAt = Date.now();
    const version = viewRef.current.version;
    const composerText = overrideText ?? inputRef.current;
    const text = composerText.trim();
    const waited = overrideText !== undefined && options?.waited === true;
    // A tapped line, or a message that waited: the composer's draft and file are the next message.
    const leavesComposer = overrideText !== undefined && (options?.leaveComposer === true || waited);
    const attachment = leavesComposer ? null : pendingAttachmentRef.current;
    const guard = {
      sendInFlight: sendInFlightRef.current, chatLoading, chatId, routeChatId, isOffline, quotaBlocked,
      streaming, text, hasAttachment: Boolean(attachment), token, creating: creatingRef.current,
      attachPicking: attachPickInFlightRef.current,
    };
    const verdict = canSend(guard);
    if (verdict !== "send" && options?.onBusy && refusalPasses(guard)) {
      options.onBusy();
      return false;
    }
    const isCurrentSession = () => session === getSessionGeneration();
    if (verdict !== "send" && waited) {
      // Refused for good before it showed (the day's messages used up): its words come back.
      restoreFailedSend({ ...waitedTurn(text, getThreadKey(), isCurrentSession), offlineId: options.offlineId }, `local-${tappedAt}`, null);
      return false;
    }
    // The composer's words wait in the thread and go out by themselves once the connection is
    // back (the owner, 2026-12-18); refused then, they return to their chat's draft. A tapped line
    // (a card's button) stays unsent, so its button stays live; so do words while others wait,
    // and neither goes later ahead of the waiting one (`useOfflineRetry`).
    if (verdict === "offline" && text && !attachment && !leavesComposer && onOfflineQueued) {
      const threadKey = getThreadKey();
      const offlineId = randomUUID();
      const back = { ...waitedTurn(text, threadKey, isCurrentSession), offlineId };
      const queued = onOfflineQueued({
        id: offlineId, text,
        threadKey,
        send: async (line, onBusy) => { await retrySend.current(line, { waited: true, offlineId, onBusy }); },
        restore: () => restoreFailedSend(back, `local-${tappedAt}`, null),
      });
      if (queued) {
        notifyWarning();
        clearComposer();
        // It shows where a send's bubble would: the newest message, scrolled up or not.
        void beforeSend?.().catch((error: unknown) => reportFailure("chat_page", error));
        return false;
      }
    }
    // Retry uses the latest handler, and only sends the same untouched draft or the tapped line.
    if (verdict === "offline") {
      const thread = getThreadKey();
      const edit = editRevision?.current;
      const selection = attachmentRevision?.current;
      const attempt = sendAttemptRef.current;
      notifyOfflineSendBlocked({
        warn: notifyWarning,
        onBlocked: () => onOfflineBlocked?.(() => {
          if (!mounted() || !isCurrentSession() || viewRef.current.version !== version ||
              getThreadKey() !== thread || sendAttemptRef.current !== attempt) return;
          if (!leavesComposer && (inputRef.current !== composerText || edit !== editRevision?.current ||
              pendingAttachmentRef.current !== attachment || selection !== attachmentRevision?.current ||
              attachPickInFlightRef.current)) return;
          void retrySend.current(options?.leaveComposer ? overrideText : undefined, options);
        }),
      });
    }
    if (verdict === "streaming") onStreamBusy?.();
    if (verdict !== "send") return false;
    const attempt = ++sendAttemptRef.current;
    tap();
    const turn: SendTurn = {
      text, composerText, attachment, threadKey: getThreadKey(), isCurrentSession,
      // A waited message's words were the composer's: refused anywhere on, they come back.
      leavesComposer: leavesComposer && !waited, ...(waited ? { waited, offlineId: options.offlineId } : {}),
      isCurrentView: () => isCurrentSession() && viewRef.current.version === version,
      isCurrentSend: () => mounted() && sendAttemptRef.current === attempt,
    };
    return prepareAdmittedSend(turn, tappedAt, version, {
      beforeSend, clearComposer, sendInFlightRef, setSendPhase, restoreFailedSend, paintUserTurn, routeSend,
    });
  }, [
    session, inputRef, editRevision, attachmentRevision, chatLoading, chatId, routeChatId, isOffline, quotaBlocked, streaming, pendingAttachmentRef,
    token, creatingRef, attachPickInFlightRef, onOfflineBlocked, onOfflineQueued, onStreamBusy, getThreadKey, paintUserTurn, routeSend,
    beforeSend, clearComposer, restoreFailedSend, viewRef, mounted, sendInFlightRef, setSendPhase,
  ]);
  useLayoutEffect(() => { retrySend.current = handleSend; });
  const sendTappedLine = useCallback((line: string) => handleSend(line, { leaveComposer: true }), [handleSend]);
  return { handleSend, sendTappedLine };
}
