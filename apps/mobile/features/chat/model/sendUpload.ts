/**
 * The file a chat send is uploading: how far it has got and its Cancel. The composer's
 * send button turns into Cancel while it runs and its status line says the percent
 * (`useSendUpload`); a cancelled upload gives the draft back (useChatSendRoute).
 *
 * It is the view's that sent it: leaving that chat hides it (`hideSendUpload`; the upload
 * itself goes on, as the send does), and sign-out clears it. A hidden upload never shows
 * again, as only the upload the store holds may write to it.
 */
import { accountTransfer } from "@/lib/auth/accountTransfer";
import type { Translate } from "@/lib/i18n/translate";
import { createValueStore } from "@/lib/listenerSet";

export type SendUpload = {
  /** 0–1 once the phone knows the file's size, else null. */
  progress: number | null;
  cancel: () => void;
};

/** What the upload reports to, and stops by. */
type UploadTransfer = {
  signal: AbortSignal;
  onProgress: (fraction: number) => void;
};

const current = createValueStore<SendUpload | null>(null);

export const sendUploadStore = { get: current.get, subscribe: current.subscribe };

/** The view that sent it is gone (another chat, another account): it no longer shows. */
export function hideSendUpload(): void {
  current.set(null);
}

/**
 * The composer's status line: while a send waits, its location or how far its file has got.
 * A lost connection is said in the thread, never in the composer
 * (`ChatOfflineFoot`, the owner, 2026-12-18).
 */
export function sendStatusLine(phase: string, upload: SendUpload | null, t: Translate): string | undefined {
  if (phase === "locating") return t("chat.locating");
  if (!upload) return undefined;
  if (upload.progress === null) return t("chat.uploading");
  if (upload.progress >= 1) return t("chat.checking_file");
  return t("chat.uploading_percent", { percent: Math.floor(upload.progress * 100) });
}

/** Starts the one upload the composer shows; `finish` once it settles, however it ends. */
export function startSendUpload(): UploadTransfer & { finish: () => void } {
  const { controller, release } = accountTransfer();
  const cancel = () => controller.abort();
  const mine = () => current.get()?.cancel === cancel;
  current.set({ progress: null, cancel });
  return {
    signal: controller.signal,
    onProgress(fraction) {
      const progress = Math.min(1, Math.max(0, fraction));
      const shown = current.get();
      // In whole percent: the status line redraws only when its number changes.
      if (mine() && Math.floor((shown?.progress ?? -1) * 100) !== Math.floor(progress * 100)) {
        current.set({ progress, cancel });
      }
    },
    finish() {
      release();
      if (mine()) current.set(null);
    },
  };
}
