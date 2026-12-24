/** What the chat's state says of a ⋮ Live talk tap. */
type MenuLiveTalkState = {
  /** Something holds the chat: a reply streaming, a file being picked, a send under way, or a call open. */
  busy: boolean;
  /** A mic take, recording or being written out: the call would leave it running out of reach. */
  voiceActive: boolean;
  offline: boolean;
};

/**
 * The ⋮ menu's Live talk row: none while the chat is busy or a take runs (the composer's old
 * button was never there then, and a call opened over them hid their controls); offline the
 * tap says why instead of opening a call; otherwise it opens one.
 */
export function liveTalkFromMenu(
  open: () => void,
  offlineTap: () => void,
  state: MenuLiveTalkState,
): (() => void) | undefined {
  if (state.busy || state.voiceActive) return undefined;
  return state.offline ? offlineTap : open;
}
