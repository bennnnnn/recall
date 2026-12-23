import { useCallback, type MutableRefObject } from "react";

import { useComposerDraftApi } from "@/features/chat/context/ComposerDraftContext";
import { useActionFeedbackOptional } from "@/contexts/ActionFeedbackContext";
import type { SendTurn } from "@/features/chat/hooks/useRestoreFailedSend";
import type { DotsTicket, SendTurnStart } from "@/features/chat/hooks/useTurnStart";
import { uploadSendAttachment } from "@/features/chat/hooks/useSendAttachment";
import { buildPendingSendAfterCreate, type SendMessageOptions } from "@/features/chat/model/sendLogic";
import { clearPendingChatTtft } from "@/features/chat/model/latency";
import { resolveSendIntercept, type SendIntercept } from "@/features/chat/model/sendIntercept";
import { onAppEvent } from "@/lib/appEvents";
import { COMPOSER_NEW_THREAD_KEY, joinWaitingWords, shouldRestoreFailedSend } from "@/features/chat/model/composerThreadDraft";
import { attachmentErrorMessage, isUploadCancelled } from "@/features/attachments/model/attachmentErrors";
import { startSendUpload } from "@/features/chat/model/sendUpload";
import type { PendingAttachment } from "@/features/attachments/model/attachments";
import { flushEmailDrafts } from "@/features/drafts/model/emailDraftFlush";
import type { ImageGenSubmit } from "@/features/images/hooks/useImageGeneration";
import { type LocationSwitch, resolveClientGeoForQuery } from "@/features/chat/model/resolveClientGeoForQuery";
import type { Message, User } from "@/lib/api";
import type { Translate } from "@/lib/i18n/translate";

/** A send whose bubble, and typing dots when they could go up, are on screen. */
export type PaintedSend = SendTurn & {
  optimisticId: string;
  /** The typing dots that went up with the bubble; null when none could. */
  dots: DotsTicket | null;
  /** The composer view at the tap; a new chat's send is dropped if the view moves on first. */
  version: number;
};

type SendPhase = "idle" | "preparing" | "uploading" | "creating";
type PendingChatSend = ReturnType<typeof buildPendingSendAfterCreate>;

type Options = {
  token: string | null;
  chatId: string | null;
  messages: Message[];
  selectedModel: string;
  imageGenerating: boolean;
  onGenerateImage?: (request: ImageGenSubmit) => void;
  /**
   * False when the chat refused the send before showing it (say, a regenerate began), or Stop took it
   * back before it went out.
   */
  sendMessage: (text: string, opts?: SendMessageOptions) => Promise<boolean>;
  sendStart: SendTurnStart;
  updateUser: (patch: Partial<User>) => Promise<void>;
  /** The account's Location switch: on, the turn need not wait for it to save. */
  locationSwitch: LocationSwitch;
  t: Translate;
  pendingAttachmentRef: MutableRefObject<PendingAttachment | null>;
  setPendingAttachment: (value: PendingAttachment | null) => void;
  setPendingOutboundId: (id: string | null) => void;
  sendInFlightRef: MutableRefObject<boolean>;
  setSendPhase: (phase: SendPhase) => void;
  /** Takes the bubble back and returns the draft to the thread it was typed in. */
  restoreFailedSend: (turn: SendTurn, optimisticId: string, attached: PendingAttachment | null) => void;
  /** A send for a chat that does not exist yet: it creates one and waits for its id. */
  sendToNewChat: (send: PaintedSend, pending: PendingChatSend, giveBack: () => void) => Promise<void>;
  /** Says a failed upload (`useUploadFailureReport`); without one, the upload's toast. */
  reportUploadFailure?: (error: unknown) => void;
};

/**
 * The send's file, uploaded while the composer shows how far it has got and Cancel in place
 * of Send. A failure comes back to be said; a cancelled one (`isUploadCancelled`) is not, as
 * the draft back in the composer says enough.
 */
async function uploadWithProgress(token: string, attachment: PendingAttachment) {
  const upload = startSendUpload();
  try {
    return await uploadSendAttachment(token, attachment, "chat", upload);
  } catch (error) {
    return { error };
  } finally {
    upload.finish();
  }
}

/**
 * Everything a painted send waits on before it is handed over, in one place. With
 * no dots at the tap the last reply was still saving (after its `stream_end`): the
 * send goes after that reply's `done`. Another wait joins this list as one more
 * promise.
 */
function dispatchGates(send: PaintedSend, sendStart: SendTurnStart): Promise<unknown> {
  const gates: Promise<void>[] = [];
  if (!send.dots) gates.push(sendStart.whenReplySettled(send.optimisticId));
  return Promise.all(gates);
}

/**
 * Queued text always uses chat's server-side picture intercept so the claim, adopted
 * chat ID and both saved rows share its durable offline ID across restarts.
 * Where a send goes once its bubble is painted: the server reads whether it is a
 * picture (POST /images/intent) while the bubble is already up, then a picture is
 * handed to image generation under that bubble, and anything else goes to chat
 * once its location, file and drafts are ready. Either way it waits on its
 * `dispatchGates` meanwhile. A send stopped or refused on the way takes its bubble
 * and dots back and returns the draft, so nothing is lost or left behind.
 */
export function useChatSendRoute({
  token,
  chatId,
  messages,
  selectedModel,
  imageGenerating,
  onGenerateImage,
  sendMessage,
  sendStart,
  updateUser,
  locationSwitch,
  t,
  pendingAttachmentRef,
  setPendingAttachment,
  setPendingOutboundId,
  sendInFlightRef,
  setSendPhase,
  restoreFailedSend,
  sendToNewChat, reportUploadFailure,
}: Options) {
  const { setInput, inputRef, stashFailedDraftForThread, getThreadKey } = useComposerDraftApi();
  const feedback = useActionFeedbackOptional();

  /** A picture is drawn under the painted bubble; a request that fails to save comes back to the composer. */
  const handToImageGeneration = useCallback(
    (intercept: Extract<SendIntercept, { kind: "generate" }>, send: PaintedSend, drafts: Promise<boolean>) => {
      const restoreImageDraft = () => {
        if (!send.isCurrentSession() || send.leavesComposer) return;
        if (!send.isCurrentView() || getThreadKey() !== send.threadKey) {
          if (send.waited) stashFailedDraftForThread(send.threadKey, send.composerText, true); else stashFailedDraftForThread(send.threadKey, send.composerText);
          return;
        }
        if (!pendingAttachmentRef.current && shouldRestoreFailedSend(inputRef.current, send.composerText)) {
          setInput(send.composerText);
          setPendingAttachment(send.attachment);
          return;
        }
        if (send.waited) setInput(joinWaitingWords(inputRef.current, send.composerText));
        else feedback?.error(t("chat.restore_draft_blocked"));
      };
      send.dots?.cancel();
      // A picture has no first token: its time-to-first-token sample is dropped.
      clearPendingChatTtft(send.optimisticId);
      onGenerateImage?.({
        prompt: intercept.prompt,
        userMessage: send.text,
        aspectRatio: null,
        referenceAttachment: intercept.reference?.attachment,
        referenceAttachmentIds: intercept.reference?.ids,
        persistenceReady: drafts,
        onPersistenceFailure: restoreImageDraft,
        userMessageId: send.optimisticId,
      });
      setPendingOutboundId(null);
      sendInFlightRef.current = false;
      setSendPhase("idle");
    },
    [
      getThreadKey, stashFailedDraftForThread, pendingAttachmentRef, inputRef, setInput, setPendingAttachment,
      feedback, t, onGenerateImage, setPendingOutboundId, sendInFlightRef, setSendPhase,
    ],
  );

  const prepare = useCallback(
    async (send: PaintedSend) => {
      const drafts = flushEmailDrafts();
      const gates = dispatchGates(send, sendStart);
      let attached = send.attachment;
      const giveBack = () => {
        send.dots?.cancel();
        restoreFailedSend(send, send.optimisticId, attached);
      };
      const stillSending = () => send.isCurrentView() && send.isCurrentSend() && (send.dots?.current() ?? true);
      /** The last check before either hand-over: every gate open, and the send still stands. */
      const clearToHandOver = async () => {
        await gates;
        return stillSending();
      };

      const deciding = resolveSendIntercept({
        text: send.text,
        attachment: attached,
        chatId,
        messages,
        canGenerate: !send.offlineId && Boolean(onGenerateImage),
        imageGenerating,
        token,
        isCurrentView: send.isCurrentView,
      });
      const intercept = deciding instanceof Promise ? await deciding : deciding;
      if (intercept.kind === "drop" || intercept.kind === "stale" || !stillSending()) return giveBack();
      if (intercept.kind === "generate") {
        if (!(await clearToHandOver())) return giveBack();
        return handToImageGeneration(intercept, send, drafts);
      }

      const authToken = token;
      if (!authToken) return giveBack();
      // The fix goes with the turn; the read decides whether the turn waits for its save.
      const geo = await resolveClientGeoForQuery(authToken, send.text, t, updateUser, locationSwitch);
      if (!geo.ok || !stillSending()) return giveBack();
      // The fix is in: "Locating…" gives way to the upload, or to nothing.
      setSendPhase(attached ? "uploading" : "preparing");
      let attachmentIds: string[] | undefined;
      if (attached) {
        const uploaded = await uploadWithProgress(authToken, attached);
        if ("error" in uploaded) {
          giveBack();
          if (!send.isCurrentView() || isUploadCancelled(uploaded.error)) return;
          return reportUploadFailure ? reportUploadFailure(uploaded.error) : feedback?.error(attachmentErrorMessage(uploaded.error, t));
        }
        ({ ids: attachmentIds, attachment: attached } = uploaded);
      }
      if (!(await drafts) || !(await clearToHandOver())) return giveBack();

      const pending = buildPendingSendAfterCreate({
        text: send.text,
        offlineId: send.offlineId, composerText: send.composerText, leavesComposer: send.leavesComposer,
        attached,
        attachmentIds,
        optimisticId: send.optimisticId,
        clientGeo: geo.clientGeo,
        model: selectedModel,
      });
      if (!chatId) return sendToNewChat(send, pending, giveBack);
      const sending = sendMessage(pending.text, pending);
      setPendingOutboundId(null);
      sendInFlightRef.current = false;
      setSendPhase("idle");
      if (!(await sending)) giveBack();
    },
    [
      chatId, messages, onGenerateImage, imageGenerating, token, sendStart, restoreFailedSend, handToImageGeneration,
      t, updateUser, locationSwitch, setSendPhase, feedback, selectedModel, sendToNewChat, sendMessage,
      setPendingOutboundId, sendInFlightRef, reportUploadFailure,
    ],
  );

  return useCallback(async (send: PaintedSend) => {
    if (!chatId) return prepare(send);
    // Upload and location checks precede the turn reducer's pending send.
    // A deleted destination must never take the draft back during that gap.
    let deleted = false;
    const tracked = { ...send, isCurrentView: () => !deleted && send.isCurrentView() };
    const stop = onAppEvent("chatsDeleted", ({ chatIds }) => {
      if (chatIds !== "all" && !chatIds.includes(chatId)) return;
      deleted = true;
      tracked.threadKey = COMPOSER_NEW_THREAD_KEY;
    });
    try {
      return await prepare(tracked);
    } finally {
      stop();
    }
  }, [chatId, prepare]);
}
