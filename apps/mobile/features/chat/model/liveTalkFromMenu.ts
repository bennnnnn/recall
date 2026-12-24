/** The chat's state, as the ⋮ menu's Live talk reads it. */
type MenuLiveTalkState = {
  streaming: boolean;
  /** A live talk call is up: one at a time. */
  callUp: boolean;
  historyPending: boolean;
  /** The send's phase: anything but "idle" is a send under way. */
  sendPhase: string;
  attachPicking: boolean;
  voiceRecording: boolean;
  voiceTranscribing: boolean;
  offline: boolean;
};

/**
 * The ⋮ menu's Live talk row: none while the chat is busy or a mic take runs (a call opened over
 * them hid their controls and left them running); offline the tap goes to the chat's offline
 * card instead of a call; otherwise it opens one.
 */
export function liveTalkFromMenu(
  open: () => void,
  offlineTap: () => void,
  s: MenuLiveTalkState,
): (() => void) | undefined {
  const busy = s.streaming || s.callUp || s.historyPending || s.sendPhase !== "idle" || s.attachPicking;
  if (busy || s.voiceRecording || s.voiceTranscribing) return undefined;
  return s.offline ? offlineTap : open;
}
