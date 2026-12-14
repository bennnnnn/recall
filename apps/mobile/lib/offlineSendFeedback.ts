/**
 * A send the connection stopped: the draft stays, a haptic says no, and `onBlocked` checks the
 * connection (no popup: the chat body's connection line says why, `useOfflineRetry`).
 */
export function notifyOfflineSendBlocked(options: {
  warn: () => void;
  onBlocked?: () => void;
}): void {
  options.warn();
  options.onBlocked?.();
}
