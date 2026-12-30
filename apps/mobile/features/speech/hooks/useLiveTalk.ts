import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type MutableRefObject,
  type RefObject,
  type SetStateAction,
} from "react";
import { AppState } from "react-native";

import { useFocusEffect } from "expo-router";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { useKeepAwakeWhile } from "@/hooks/useKeepAwakeWhile";
import { api } from "@/lib/api";
import type { Message } from "@/lib/api";
import { speechLanguageHint } from "@/features/speech/api";
import { applyLiveTalkChatEvent, type LiveTalkSpeakEvent } from "@/features/speech/model/liveTalkEvents";
import {
  liveTalkErrorGate,
  liveTalkGate,
  liveTalkGateMessageKey,
  liveTalkShouldAttachSession,
  liveTalkShouldCloseOnAppState,
  liveTalkShouldCloseOnChatChange,
  type LiveTalkGate,
  type LiveTalkPhase,
} from "@/features/speech/model/liveTalkLogic";
import type { LiveTalkCall } from "@/features/speech/model/liveTalkCall";
import { stopReadAloud } from "@/features/speech/model/readAloudSession";
import { getDeviceTimezone } from "@/lib/datetime/deviceTimezone";
import { emitAppEvent } from "@/lib/appEvents";
import { useLatestRef } from "@/lib/latestRef";
import { sayUnlessOffline } from "@/lib/network/connectionLine";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { reportFailure } from "@/lib/sentry";
import { loadExpoAudio, requestVoicePermission } from "@/lib/speech/voiceAudio";
import { showPermissionOff } from "@/lib/permissionOff";
import { useRetryOnTop } from "@/ui/hooks/useRetryOnTop";
import { useAndroidBack } from "@/ui/overlay/useAndroidBack";
import { useLiveTalkEvents } from "@/features/speech/hooks/useLiveTalkEvents";
import { useLiveTalkPersistence } from "@/features/speech/hooks/useLiveTalkPersistence";

/**
 * What live talk takes from the chat screen it runs on: the chat a turn lands in and
 * how its bubbles show. Speech owns this shape, so it never imports the chat feature
 * (code-health audit ARCH-10).
 */
type Options = {
  token: string | null;
  chatId: string | null;
  /** The model a typed message here would be sent with: a spoken turn is the same chat turn. */
  model: string | null;
  /** The open chat's id, or a new chat made the open one while the call is still open. No call
   * starts on null (none could be made) or undefined (the chat has said why). */
  ensureChatId: (isCurrent: () => boolean) => Promise<string | null | undefined>;
  /** Whether the chat on screen when it was called is still the one there: a call takes no chat of
   * its own over one opened while it was starting. */
  viewNow: () => () => boolean;
  /** Changes the thread on screen, which the chat owns: live talk's turns, named "live_talk". */
  /** Names the call's chat: a turn that ends after the user left it waits for that chat. */
  editThread: (update: SetStateAction<Message[]>, source: "live_talk", chatId?: string) => boolean | void;
  isOffline: boolean;
  onUpgrade: () => void;
  onScrollToLatest: () => void;
  newMessageCountRef: MutableRefObject<number>;
  /** A turn was saved; `userText` is its own user line, for a chat that may not be on screen. */
  onFirstReply: (chatId?: string | null, userText?: string) => void;
  t: (key: string) => string;
};

// The call's parts load when live talk starts, not with the chat screen.
function loadLiveTalkCall() {
  return import("@/features/speech/model/liveTalkCall");
}

/** Best-effort, as the cue itself is: a chime that cannot load never fails Live Talk. */
function playCue(kind: "start" | "end"): Promise<void> {
  return import("@/features/speech/model/liveTalkSfx")
    .then(({ playLiveTalkCue }) => playLiveTalkCue(kind))
    .catch(() => {});
}

/** Why live talk did not start, or stopped: the plans, Settings for the mic, or a message. */
function showLiveTalkGate(
  gate: LiveTalkGate,
  { feedback, onUpgrade, onAskAgain, t }: {
    feedback: ReturnType<typeof useActionFeedbackOptional>;
    onUpgrade: () => void;
    /** Starts the call again, which shows the phone's microphone prompt. */
    onAskAgain: () => void;
    t: (key: string) => string;
  },
): void {
  if (gate === "upgrade") {
    onUpgrade();
    return;
  }
  // The API client already sent the account to the consent step.
  if (gate === "consent") return;
  if (gate === "mic_permission" || gate === "mic_declined") {
    showPermissionOff(feedback, "microphone", gate === "mic_declined" ? onAskAgain : null);
    return;
  }
  reportRecoverableError(feedback, t(liveTalkGateMessageKey(gate)));
}

/** The microphone, asked for before the call connects: no minutes go to a call that cannot hear. */
/**
 * The microphone, checked before the call's face shows: the OS prompt sends the app to the
 * background (Android), which closes an open call screen (`liveTalkShouldCloseOnAppState`).
 */
async function micGate(): Promise<LiveTalkGate> {
  const mod = loadExpoAudio();
  if (!mod) return "unavailable";
  try {
    const permission = await requestVoicePermission(mod);
    if (permission.granted) return "ok";
    return permission.canAskAgain ? "mic_declined" : "mic_permission";
  } catch (error) {
    reportFailure("live_talk", error);
    return "unavailable";
  }
}

/**
 * Puts a call's event in its chat's thread. A live line for a chat off screen is dropped, never
 * held: replayed on return, it doubled the saved row the page brought (review of #3193). Its
 * saved turn (`done`) is still held for its chat.
 */
function useApplyLiveEvent(editThread: Options["editThread"], chatId: string | null) {
  const screenChat = useLatestRef(chatId);
  return useCallback(
    (event: LiveTalkSpeakEvent, turnId: string, callChatId: string) => {
      if (event.type === "done" || callChatId === screenChat.current) {
        return editThread((prev) => applyLiveTalkChatEvent(prev, turnId, event), "live_talk", callChatId);
      }
      // A line of a chat left during the call: that chat's kept page lacks it, and painted on a
      // return before the turn's end it would show no turn at all (review of #3193).
      emitAppEvent("chatPageStale", { chatId: callChatId });
      return false;
    },
    [editThread, screenChat],
  );
}

/**
 * Leaving the chat hangs up, for a page opened over it (Settings, To-do, Library: the chat stays
 * mounted under them) as for a chat closed: no mic is left open with no ✕ in sight.
 */
function useHangUpOnLeave(closeRef: RefObject<() => void>) {
  useFocusEffect(useCallback(() => () => closeRef.current(), [closeRef]));
}

/** Whether the face is at the bottom and the chat shows; every call opens full screen. */
function useDock() {
  const [docked, setDocked] = useState(false);
  const toggleDocked = useCallback(() => setDocked((now) => !now), []);
  return { docked, setDocked, toggleDocked, dockedNow: useLatestRef(docked) };
}

export function useLiveTalk({
  token,
  chatId,
  model,
  ensureChatId, viewNow,
  editThread,
  isOffline,
  onUpgrade,
  onScrollToLatest,
  newMessageCountRef,
  onFirstReply,
  t,
}: Options) {
  const feedback = useActionFeedbackOptional();
  const [visible, setVisible] = useState(false);
  const committedVisible = useLatestRef(visible);
  useKeepAwakeWhile("live-talk", visible);
  const [phase, setPhase] = useState<LiveTalkPhase>("idle");
  const [muted, setMuted] = useState(false);
  const mutedNow = useLatestRef(muted);
  /** The reply's audio is playing on the phone: the only time the orb moves. */
  const [voicePlaying, setVoicePlaying] = useState(false);
  const { docked, setDocked, toggleDocked, dockedNow } = useDock();
  const callRef = useRef<LiveTalkCall | null>(null);
  const turnChatIdRef = useRef<string | null>(null);
  const visibleRef = useRef(false);
  /** The start chime of this call has begun: its close plays the end one. */
  const startCuedRef = useRef(false);
  const sessionGenRef = useRef(0);
  const closeRef = useRef<() => void>(() => {});
  const openRef = useRef<() => void>(() => {});
  const askAgain = useRetryOnTop(openRef);
  /** Aborts the call still connecting: a hang-up leaves nothing half open. A call that ends
   * itself (`onClosed`) closes only while it is still the one open (`sessionGenRef`). */
  const connectingRef = useRef<AbortController | null>(null);

  const alertForGate = useCallback(
    (gate: LiveTalkGate) => showLiveTalkGate(gate, { feedback, onUpgrade, onAskAgain: askAgain, t }),
    [feedback, onUpgrade, askAgain, t],
  );

  const applyEvent = useApplyLiveEvent(editThread, chatId);
  const settle = useLiveTalkPersistence({
    newMessageCountRef, onScrollToLatest, onFirstReply, applyEvent,
  });
  const { onView, onThread } = useLiveTalkEvents({ visibleRef, applyEvent, settle, setPhase, setVoicePlaying });

  const close = useCallback(() => {
    sessionGenRef.current += 1;
    connectingRef.current?.abort();
    connectingRef.current = null;
    // The end chime answers the start one: a call closed before its chime played ends quietly.
    const shouldCueEnd = startCuedRef.current || callRef.current != null;
    startCuedRef.current = false;
    visibleRef.current = false;
    const call = callRef.current;
    callRef.current = null;
    call?.hangUp();
    setMuted(false);
    setVoicePlaying(false);
    setPhase("idle");
    setVisible(false);
    if (shouldCueEnd) void playCue("end");
  }, []);

  const open = useCallback(async () => {
    if (!token) return;
    if (isOffline || visibleRef.current) return; // Offline: the chat's offline card says why. A call up: one at a time.
    const gen = sessionGenRef.current + 1;
    sessionGenRef.current = gen;
    const current = () => liveTalkShouldAttachSession(gen, sessionGenRef.current), inView = viewNow();
    const mic = await micGate();
    if (!current()) return;
    if (mic !== "ok") return alertForGate(mic);
    // The face shows on the tap, connecting; the checks and the connect run behind it.
    turnChatIdRef.current = chatId;
    // A reply still read aloud stops as the call takes over the audio.
    stopReadAloud();
    visibleRef.current = true;
    setMuted(false);
    setPhase("connecting");
    setDocked(false);
    setVisible(true);
    /** Leaves the screen, saying why when a gate stopped the call, unless it was closed meanwhile. */
    const leave = (gate: LiveTalkGate | null, error?: unknown) => {
      if (!current()) return;
      startCuedRef.current = false;
      visibleRef.current = false;
      setVisible(false);
      setPhase("idle");
      // Down: the chat's offline card says it. Up: said, unless another call has started since.
      if (gate) sayUnlessOffline(error, () => { if (sessionGenRef.current === gen) alertForGate(gate); });
    };
    try {
      const gate = liveTalkGate(await api.liveTalkStatus(token));
      if (!current()) return;
      if (gate !== "ok") return leave(gate);
      if (!inView()) return leave(null); // no chat is made for a view already left
      const activeChatId = await ensureChatId(() => current() && inView());
      if (!current()) return;
      // Its turns are saved to this chat: without one, a call would keep nothing.
      if (!activeChatId) return leave(activeChatId === null && inView() ? "no_chat" : null);
      turnChatIdRef.current = activeChatId;
      startCuedRef.current = true;
      await playCue("start");
      if (!current()) return;
      const connecting = new AbortController();
      connectingRef.current = connecting;
      const { startLiveTalkCall } = await loadLiveTalkCall();
      const call = await startLiveTalkCall({
        chatId: activeChatId,
        token,
        language: speechLanguageHint() ?? null,
        model,
        clientTimezone: getDeviceTimezone(),
        signal: connecting.signal,
        mutedAtStart: () => mutedNow.current, wordsShown: () => dockedNow.current,
        onView,
        onThread: (turnId, event) => onThread(turnId, event, activeChatId), // its chat's, even once left
        onSay: (key) => reportRecoverableError(feedback, t(key)),
        onClosed: (closedGate) => {
          if (!current()) return;
          closeRef.current();
          if (closedGate) alertForGate(closedGate);
        },
      });
      if (connectingRef.current === connecting) connectingRef.current = null;
      if (!current()) return call.hangUp();
      callRef.current = call;
    } catch (error) {
      leave(liveTalkErrorGate(error), error);
    }
  }, [token, isOffline, chatId, model, alertForGate, ensureChatId, viewNow, onView, onThread, feedback, t, mutedNow, setDocked, dockedNow]);
  // Bound once the render commits: the call's callbacks, and Allow on the microphone's red message.
  useLayoutEffect(() => { closeRef.current = close; openRef.current = () => void open(); });

  const toggleMute = useCallback(() => {
    const next = !muted;
    setMuted(next);
    callRef.current?.setMuted(next);
  }, [muted]);

  const stop = useCallback(() => { callRef.current?.stop(); }, []);

  // Asked only while the chat is the screen on top (AndroidBackScreen).
  useAndroidBack(visible, close);

  useEffect(() => {
    if (!liveTalkShouldCloseOnChatChange(turnChatIdRef.current, chatId)) return;
    close();
  }, [chatId, close]);

  useEffect(() => {
    if (!visible) return;
    const sub = AppState.addEventListener("change", (state) => {
      if (liveTalkShouldCloseOnAppState(state)) closeRef.current();
    });
    return () => sub.remove();
  }, [visible]);

  useEffect(() => {
    // Fast Refresh keeps `visible` and drops the call: a face with no call hears nothing.
    if (committedVisible.current && !callRef.current && !connectingRef.current) close();
  }, [committedVisible, close]);

  useHangUpOnLeave(closeRef);

  return {
    visible,
    phase,
    voicePlaying,
    muted,
    open,
    close,
    stop, docked, toggleDocked,
    toggleMute,
  };
}
