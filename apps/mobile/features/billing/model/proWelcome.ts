/**
 * The thanks for going Pro: a short popup with confetti, once per account, after this phone
 * turned Pro on.
 *
 * Only the plans page's own actions call it (a purchase, a trial start, a restore), and only
 * once the server holds the plan the store sold, from an account that was Free when the user
 * tapped. Nothing that merely reads the plan does: a launch, a plan refresh, the store's
 * listener (a renewal, a sync of a plan bought elsewhere), the webhook. So an account already
 * on Pro never sees it, an update included, and neither does a renewal.
 *
 * Once per account: a file names the account as welcomed before it shows, and it never shows
 * for that account again on this phone (a lapse and a second purchase included).
 */
import { createValueStore } from "@/lib/listenerSet";
import { prefFilePath, readPrefFile, safePrefUserId, writePrefFile } from "@/lib/storage/filePrefs";

/** The welcome due: the account it is for. */
type ProWelcomeDue = { account: string };

const due = createValueStore<ProWelcomeDue | null>(null);
/** Accounts welcomed this session: a second call before the file is written does nothing. */
const started = new Set<string>();

export const subscribeProWelcome = due.subscribe;

export function proWelcomeDue(): ProWelcomeDue | null {
  return due.get();
}

export function dismissProWelcome(): void {
  due.set(null);
}

/**
 * Settles once no welcome is due: at once when none is, else when it closes. The trial
 * reminder's ask (the app's dialog, then the OS prompt) waits for it, so it never covers the
 * thanks while the thanks times out behind it.
 */
export function afterProWelcome(): Promise<void> {
  return new Promise((resolve) => {
    if (due.get() == null) {
      resolve();
      return;
    }
    const stop = due.subscribe(() => {
      if (due.get() != null) return;
      stop();
      resolve();
    });
  });
}

function welcomedFile(account: string): string | null {
  return prefFilePath(`recall.pro-welcomed.${safePrefUserId(account)}.txt`);
}

/** The plans page turned Pro on for `account`: the welcome is due, unless it was shown before. */
export async function welcomeToPro(account: string): Promise<void> {
  if (started.has(account)) return;
  started.add(account);
  const file = welcomedFile(account);
  if ((await readPrefFile(file)) === "1") return;
  await writePrefFile(file, "1");
  due.set({ account });
}
