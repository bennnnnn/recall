/**
 * The welcome to Pro: a short sheet, once per account, after this phone turned Pro on.
 *
 * Only the plans page's own actions call it (a purchase, a trial start, a restore), and only
 * once the server holds the plan the store sold, from an account that was Free when the user
 * tapped. Nothing that merely reads the plan does: a launch, a plan refresh, the store's
 * listener (a renewal, a sync of a plan bought elsewhere), the webhook. So an account already
 * on Pro never sees it, an update included, and neither does a renewal.
 *
 * Once per account: a file names the account as welcomed before the sheet shows, and the
 * sheet never shows for it again on this phone (a lapse and a second purchase included).
 */
import { currentStoreTrial } from "@/features/billing/model/purchases";
import { createValueStore } from "@/lib/listenerSet";
import { prefFilePath, readPrefFile, safePrefUserId, writePrefFile } from "@/lib/storage/filePrefs";

/** The sheet due: its account, and when a free trial renews, as the store says it. */
export type ProWelcome = {
  account: string;
  /** A free trial started: the sheet says so. */
  trial: boolean;
  /** The store's end of that trial, when it gave one; never this phone's guess. */
  renews: Date | null;
};

const due = createValueStore<ProWelcome | null>(null);
/** Accounts welcomed this session: a second call before the file is written does nothing. */
const started = new Set<string>();

export const subscribeProWelcome = due.subscribe;

export function proWelcomeDue(): ProWelcome | null {
  return due.get();
}

export function dismissProWelcome(): void {
  due.set(null);
}

function welcomedFile(account: string): string | null {
  return prefFilePath(`recall.pro-welcomed.${safePrefUserId(account)}.txt`);
}

/** The store's trial end, if a free trial is on and will renew. */
async function storeTrialEnd(): Promise<Date | null> {
  return (await currentStoreTrial())?.ends ?? null;
}

/**
 * The plans page turned Pro on for `account`: the welcome is due, unless it was shown before.
 * `trial`: the package bought had a free trial (a restore does not know; the store says).
 */
export async function welcomeToPro(
  account: string,
  trial: boolean,
  trialEnd: () => Promise<Date | null> = storeTrialEnd,
): Promise<void> {
  if (started.has(account)) return;
  started.add(account);
  const file = welcomedFile(account);
  if ((await readPrefFile(file)) === "1") return;
  await writePrefFile(file, "1");
  const renews = await trialEnd().catch(() => null);
  due.set({ account, trial: trial || renews != null, renews });
}
