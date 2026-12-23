import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject, type Dispatch, type SetStateAction } from "react";
import { useTranslation } from "react-i18next";

import type { Message } from "@/lib/api";
import { getSessionGeneration } from "@/lib/auth/session";
import { useDeliveryNotice, useTurnRecovery, type PageEdges } from "@/features/chat/hooks/useTurnRecovery";
import { useChatTransport } from "@/features/chat/hooks/useChatTransport";
import { useChatTurnActions } from "@/features/chat/hooks/useChatTurnActions";
import { useDroppedTurnReconcile } from "@/features/chat/hooks/useDroppedTurnReconcile";
import { useStreamingDraftPublisher } from "@/features/chat/hooks/useStreamingDraftPublisher";
import { useThreadEdits } from "@/features/chat/hooks/useThreadEdits";
import { useTurnStart } from "@/features/chat/hooks/useTurnStart";
import { useUnsentOfDeletedChats } from "@/features/chat/hooks/useUnsentOfDeletedChats";
import {
  headRejectedSend, initialChatTurnState, type ChatTurnEvent, type DroppedTurnFollow,
} from "@/features/chat/model/chatTurnCore";
import { firstUserText, type FirstReplyContext } from "@/features/chat/model/firstReply";
import { runChatTurnCommands, type ChatTurnEffects } from "@/features/chat/model/chatTurnEffects";
import { createTurnEffectsSlot } from "@/features/chat/model/turnEffectsSlot";
import { reduceChatTurn } from "@/features/chat/model/chatTurnState";
import { popLastAssistantMessage } from "@/features/chat/model/regenerateLogic";
import type { ComposerSendDraft, RejectedSend } from "@/features/chat/model/sendLogic";
import type { TurnUsage } from "@/features/chat/model/socketReduce";
import { createStreamCueGate } from "@/features/chat/model/streamFeedback";

type UseChatOptions = {
  /** The view's first saved reply: its chat reaches the drawer and gets its title. */
  onFirstReply?: (reply: FirstReplyContext) => void;
  /** Called when the server or socket reports an error */
  onError?: (message: string, code?: string, cause?: string) => void;
  /** The day's usage a finished turn reports. */
  onUsage?: (usage: TurnUsage) => void;
  /** A refused send's text, back for the composer. */
  onDraftReturned?: (draft: ComposerSendDraft) => void;
};

/** The user's message an opened chat's follow waits on the reply to; none for other follows. */
function awaitedOf(follow: DroppedTurnFollow): string | undefined {
  return follow.via === "opened" ? follow.messageId : undefined;
}

/**
 * The chat on screen and its turn. The turn is the state machine in chatTurnState.ts;
 * this hook holds it, runs the commands each step returns and mirrors what the screen
 * shows into React state (code-health audit CLAR-04). It is the thread's one owner: every
 * other writer changes the list through `editThread`, a step of the same machine.
 */
export function useChat(token: string | null, chatId: string | null, { onError, onFirstReply, onUsage, onDraftReturned }: UseChatOptions = {}) {
  const { t } = useTranslation();
  const [messages, setMessages] = useState<Message[]>([]);
  const [streaming, setStreaming] = useState(false);
  const [finalizing, setFinalizing] = useState(false);
  const [sendingMessageId, setSendingMessageId] = useState<string | null>(null);
  const [unacknowledged, setUnacknowledged] = useState<string | null>(null);
  const [rejectedSend, setRejectedSend] = useState<RejectedSend | null>(null);
  const [cue] = useState(createStreamCueGate);
  const publishDraft = useStreamingDraftPublisher();
  const sessionGeneration = getSessionGeneration();
  const turn = useRef(initialChatTurnState(chatId, sessionGeneration));
  const messagesRef = useRef(messages);
  const pageEdgesRef = useRef<PageEdges>({ older: false, newer: false }); // Kept by useChatRouteLoader.
  const [effects] = useState(() => createTurnEffectsSlot<ChatTurnEffects>(runChatTurnCommands));
  const { viewIdentity, isCurrentView } = useChatView(chatId, token != null, sessionGeneration);

  /** One step of the turn: reduce, run what it asks for, show what changed. */
  const step = useCallback((event: ChatTurnEvent) => {
    const previous = turn.current;
    const next = reduceChatTurn(previous, event, Date.now());
    turn.current = next.state;
    effects.run(next.commands);
    const shown = turn.current;
    if (shown.phase !== previous.phase) {
      setStreaming(shown.phase !== "idle");
      setFinalizing(shown.phase === "finalizing");
    }
    if (shown.sendingMessageId !== previous.sendingMessageId) setSendingMessageId(shown.sendingMessageId);
    const send = shown.pending;
    if (send !== previous.pending) setUnacknowledged(send?.dispatched && !send.accepted ? send.clientMessageId ?? null : null);
    const head = headRejectedSend(shown);
    if (head !== headRejectedSend(previous)) setRejectedSend(head);
    if (shown.draft !== previous.draft) publishDraft(shown.draft);
  }, [effects, publishDraft]);

  const { acknowledge, status } = useTurnRecovery({ chatId, isCurrentView, messages, step, edges: pageEdgesRef });
  const transport = useChatTransport({
    chatId,
    isCurrentView,
    ttftTurnId: () => turn.current.ttftTurnId,
    onPayload: (boundChatId, payload, ttftTurnId) => {
      if (!isCurrentView() || boundChatId !== chatId) return;
      const id = turn.current.clientMessageId;
      if (id && (payload.user_message_saved === true || (payload.type === "done" && payload.message_id))) acknowledge(id);
      step({ type: "frame", payload, ttftTurnId });
    },
    onFallback: (socket, signal) => {
      if (!isCurrentView() || transport.currentSocket() !== socket || signal.reason === "connect_timeout") return;
      step({ type: "socket_fallback", transport: socket, signal });
    },
    onSendFailure: (error, ttftTurnId) => step({ type: "send_failed", error, ttftTurnId }),
    onRegenerateFailure: (error) => step({ type: "regenerate_failed", error }),
  });
  const { connect, sendViaSse, regenerateViaSse, currentSocket, detach } = transport;
  const followDroppedTurn = useDroppedTurnReconcile({
    confirmed: (id) => step({ type: "confirmed", ids: new Set([id]) }),
    token, chatId, isCurrentView,
    messages: () => messagesRef.current,
    attempt: () => turn.current.attempt, clientMessageId: () => turn.current.clientMessageId,
    streaming: () => turn.current.phase !== "idle",
  });

  const popForRegenerate = useRegenerateBackup(messagesRef, setMessages, turn);
  useLayoutEffect(() => {
    messagesRef.current = messages;
  }, [messages]);
  useLayoutEffect(() => {
    effects.attach({
      t,
      setMessages,
      popForRegenerate,
      cue,
      onFirstReply: (reply) => onFirstReply?.({ ...reply, chatId, firstUserText: firstUserText(messagesRef.current) }),
      onError, onUsage, onDraftReturned,
      dropSocket: transport.dropSocket, abortSse: transport.abortSse, cancelSocket: transport.cancelSocket,
      followDroppedTurn: (follow, claimed, polls, pollMs) => followDroppedTurn(
        (result) => step({ type: "dropped_turn", follow, result }), { claimed, polls, pollMs, awaiting: awaitedOf(follow) }),
    });
  }, [
    t, chatId, popForRegenerate, cue, onError, onFirstReply, onUsage, onDraftReturned,
    transport.dropSocket, transport.abortSse, transport.cancelSocket, followDroppedTurn, step, effects,
  ]);

  // A new chat or account: the transport detaches (SSE drains, as a WebSocket close would).
  useEffect(() => {
    detach();
    step({ type: "view_changed", chatId, session: sessionGeneration });
  }, [viewIdentity, chatId, sessionGeneration, detach, step]);

  const editThread = useThreadEdits({ chatId, isCurrentView, step, turn });
  useUnsentOfDeletedChats(turn, step);

  const onUnreachable = useCallback(() => effects.current?.onError?.(t("common.unreachable")), [effects, t]);
  const actions = useChatTurnActions({
    token, chatId, isCurrentView, turn, step, messagesRef, transport: { connect, sendViaSse, regenerateViaSse, currentSocket }, onUnreachable,
  });
  /** A page just read ends on the user's message, sent moments ago: follow its reply (chatTurnState). */
  const followOpenedTurn = useCallback((messageId: string) => step({
    type: "follow_opened_turn", messageId, clientMessageId: messagesRef.current.find((row) => row.id === messageId)?.client_message_id ?? undefined,
  }), [step]);
  const sendStart = useTurnStart({ canStart: Boolean(token && chatId), isCurrentView, turn, step, streaming, finalizing });

  const delivery = useDeliveryNotice(rejectedSend, status, unacknowledged);
  return { messages, pageEdgesRef, editThread, streaming, finalizing, sendingMessageId, ...delivery, ...actions, sendStart, connect, followOpenedTurn };
}

function useChatView(chatId: string | null, authenticated: boolean, sessionGeneration: number) {
  // A -> B -> A is a new view: callbacks for the first A stay detached.
  const viewIdentity = useMemo(() => ({ chatId, authenticated, sessionGeneration }), [chatId, authenticated, sessionGeneration]);
  const view = useRef({ mounted: true, identity: viewIdentity });
  const isCurrentView = useCallback(
    () => view.current.mounted && view.current.identity === viewIdentity && getSessionGeneration() === viewIdentity.sessionGeneration,
    [viewIdentity],
  );

  useLayoutEffect(() => { view.current.identity = viewIdentity; }, [viewIdentity]);
  // Unmounted, the view's late callbacks change nothing.
  useEffect(() => {
    const current = view.current;
    current.mounted = true;
    return () => { current.mounted = false; };
  }, []);
  return { viewIdentity, isCurrentView };
}

function useRegenerateBackup(
  messagesRef: RefObject<Message[]>,
  setMessages: Dispatch<SetStateAction<Message[]>>,
  turn: RefObject<ReturnType<typeof initialChatTurnState>>,
) {
  /** Regenerate pops the last answer; a newer list's answer is the one kept to restore. */
  return useCallback(() => {
    messagesRef.current = popLastAssistantMessage(messagesRef.current).messages;
    setMessages((previous) => {
      const latest = popLastAssistantMessage(previous);
      const backup = latest.backup;
      if (backup) turn.current = reduceChatTurn(turn.current, { type: "regenerate_backup", backup }, Date.now()).state;
      messagesRef.current = latest.messages;
      return latest.messages;
    });
  }, [messagesRef, setMessages, turn]);
}
