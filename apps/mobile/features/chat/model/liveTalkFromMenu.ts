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

/** The ⋮ menu's Live talk row: what its tap does, and whether it waits. */
export type MenuLiveTalk = { onPress: () => void; disabled: boolean };

/**
 * The ⋮ menu's Live talk row. It waits (greyed, in its place, so no row moves under a finger)
 * while the chat is busy or a mic take runs: a call opened over them hid their controls and left
 * them running. Offline the tap goes to the chat's offline card instead of a call.
 */
export function liveTalkFromMenu(open: () => void, offlineTap: () => void, s: MenuLiveTalkState): MenuLiveTalk {
  const busy = s.streaming || s.callUp || s.historyPending || s.sendPhase !== "idle" || s.attachPicking;
  return { onPress: s.offline ? offlineTap : open, disabled: busy || s.voiceRecording || s.voiceTranscribing };
}
