/**
 * The realtime (WebRTC) mic streams open now, live talk's and live dictation's. The composer
 * mic puts the audio session back to playback after a dictation call closes, never while
 * another call still holds a mic: on iOS that turns WebRTC's input off, and on Android it
 * resets the mode (`callAudio.ts`). No WebRTC is loaded here.
 */
const open = new Set<object>();

export function markMicOpen(stream: object): void {
  open.add(stream);
}

export function markMicClosed(stream: object): void {
  open.delete(stream);
}

export function realtimeMicOpen(): boolean {
  return open.size > 0;
}
