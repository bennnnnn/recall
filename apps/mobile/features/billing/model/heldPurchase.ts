/**
 * A purchase the store holds for approval or payment (Ask to Buy, a Play slow payment, a
 * bank's check): the plan it was for, and since when. While one waits, no second purchase
 * is offered.
 *
 * On Android that is what keeps a second charge away: the other period bought while one waits
 * starts a separate subscription, and both are charged once the first clears, which a slow
 * payment can take days to do. So there the hold is kept on disk for its account, through
 * relaunches, for up to a week. On iOS both periods share one subscription group, so the
 * hold is the session's and lets go after 30 minutes.
 *
 * RevenueCat reports neither a declined Ask to Buy nor a payment never made, so a hold ends
 * when the store grants a plan, the user restores purchases, or it expires. A sign-out only
 * takes it off the screen: the payment still waits at the store, so Android's file stays for
 * the account that made it, and its next sign-in within the week holds again. Letting go at
 * sign-out once let a sign-out and back in buy the other period beside the waiting one. The
 * file names its account and no other account ever loads it.
 */
import { Platform } from "react-native";

import { durableFile } from "@/lib/storage/durableFile";
import { createValueStore } from "@/lib/listenerSet";
import type { PaidPlanId, PlanId } from "@/lib/plan";

type Hold = { plan: PaidPlanId; since: number };

const held = createValueStore<Hold | null>(null);
/** Android's hold across launches: "account|plan|since". A durable file (`lib/storage/durableFile.ts`):
 * the cache directory, which the OS empties when storage runs low, could drop it mid-purchase. */
const heldFile = durableFile("recall-held-purchase.txt", "recall-held-purchase.txt");

const ANDROID_HOLD_MS = 7 * 24 * 60 * 60_000;
const IOS_HOLD_MS = 30 * 60_000;

function holdMs(): number {
  return Platform.OS === "android" ? ANDROID_HOLD_MS : IOS_HOLD_MS;
}

export const subscribeHeldPurchase = held.subscribe;

/** The plan a held purchase is for, or null. */
export function heldPurchase(): PaidPlanId | null {
  return held.get()?.plan ?? null;
}

export function holdPurchase(account: string, plan: PaidPlanId, now: number = Date.now()): void {
  held.set({ plan, since: now });
  if (Platform.OS === "android") void heldFile.write([account, plan, now].join("|"));
}

/** Lets go of the hold, here and on disk (a restore, a plan granted, a hold past its time). */
export function releaseHeldPurchase(): Promise<void> {
  held.set(null);
  return heldFile.clear();
}

/** A sign-out: the next account sees no hold, and Android's file stays for the account that
 * made it (`loadHeldPurchase`). */
export function forgetHeldPurchase(): void {
  held.set(null);
}

/** The store grants the paid plan: a purchase waiting for it has gone through. */
export function settleHeldPurchase(plan: PlanId): void {
  if (held.get() && plan !== "free") void releaseHeldPurchase();
}

/** A hold older than its platform allows lets go. */
export function expireHeldPurchase(now: number = Date.now()): void {
  const waiting = held.get();
  if (waiting && now - waiting.since >= holdMs()) void releaseHeldPurchase();
}

/**
 * As the store is set up for `account`, before anything can be bought: its hold from an
 * earlier launch or sign-in while still due. Another account's hold still due is left on
 * disk for that account; one past its time, or for no plan sold now, is deleted.
 */
export async function loadHeldPurchase(account: string, now: number = Date.now()): Promise<void> {
  const raw = await heldFile.read();
  if (raw === null) return;
  const [owner, plan, since] = raw.split("|");
  const at = Number(since);
  const due = Boolean(owner) && plan === "pro" && Number.isFinite(at) && now - at < holdMs();
  if (!due) await heldFile.clear();
  else if (owner === account) held.set({ plan: "pro", since: at });
}
