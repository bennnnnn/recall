/**
 * When the phone's own rating prompt (App Store, Google Play) is asked for. Only ever that
 * prompt: Apple refuses an app with a star sheet of its own (App Review 5.6.1), and Google asks
 * that nothing be put before its card. The stores decide whether it shows and tell nobody.
 *
 * It is asked at a pause after something went well (a thumbs-up, or New chat after a good
 * reply), never while the user types, and only of someone who has used the app for real.
 */
import { AppState, Keyboard } from "react-native";

import { onAppEvent } from "@/lib/appEvents";
import { localDayKey } from "@/lib/datetime/dayKey";
import { reportFailure } from "@/lib/sentry";
import { createFilePref } from "@/lib/storage/filePrefs";

const DAYS_NEEDED = 3;
const REPLIES_NEEDED = 10;
/** Apple shows it at most three times a year: a third of a year between asks. */
const ASK_AGAIN_AFTER_MS = 122 * 24 * 60 * 60 * 1000;
/** The screen the user moved to settles first. */
const PAUSE_MS = 1_200;

/** Different days with a finished reply, the last of them, finished replies, the last ask. */
type Use = { days: number; lastDay: string; replies: number; askedAt: number };

const ratingUse = createFilePref<Use>(
  "recall.rating.txt",
  (raw) => {
    const [days, lastDay = "", replies, askedAt] = (raw ?? "").split("|");
    return { days: Number(days) || 0, lastDay, replies: Number(replies) || 0, askedAt: Number(askedAt) || 0 };
  },
  ({ days, lastDay, replies, askedAt }) => [days, lastDay, replies, askedAt].join("|"),
);

/** The last message got a whole reply, not disliked since: anything else is no time to ask. */
let wentWell = false;
/** A message is still without its reply: a thumb on an older one is no pause. */
let unanswered = false;
let waiting: ReturnType<typeof setTimeout> | null = null;

/** A chat reply ended: whole, or not. */
async function noteReply(whole: boolean): Promise<void> {
  wentWell = whole;
  unanswered = false;
  if (!whole) return;
  // One read, then a write with no wait between them: two replies never count as one.
  await ratingUse.get();
  const use = ratingUse.peek()!;
  const today = localDayKey(new Date());
  await ratingUse.set({
    ...use,
    days: use.days + (use.lastDay === today ? 0 : 1),
    lastDay: today,
    replies: use.replies + 1,
  });
}

/** A thumb on a reply: up is a good moment, down is not. */
function noteThumb(up: boolean): void {
  wentWell = up && !unanswered;
  if (up) offerRating();
}

/** A pause where the prompt would interrupt nothing: it is asked for if it is due. */
function offerRating(): void {
  if (!wentWell || waiting !== null) return;
  waiting = setTimeout(() => {
    waiting = null;
    void askIfDue().catch((error: unknown) => reportFailure("store_rating", error));
  }, PAUSE_MS);
}

async function askIfDue(): Promise<void> {
  const use = await ratingUse.get();
  if (use.days < DAYS_NEEDED || use.replies < REPLIES_NEEDED) return;
  if (use.askedAt && Date.now() - use.askedAt < ASK_AGAIN_AFTER_MS) return;
  const store = loadStoreReview();
  // TestFlight, or a phone without the store: no ask is spent.
  if (!store || !(await store.isAvailableAsync())) return;
  if (!wentWell || Keyboard.isVisible() || AppState.currentState !== "active") return;
  await ratingUse.set({ ...ratingUse.peek()!, askedAt: Date.now() });
  try {
    await store.requestReview();
  } catch (error) {
    // The store never took it: the next good moment asks again.
    await ratingUse.set({ ...ratingUse.peek()!, askedAt: use.askedAt });
    throw error;
  }
}

/** Loaded only when due, and only in a build that has it: its JS needs its native module. */
function loadStoreReview(): typeof import("expo-store-review") | null {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- lazy, as expo-store-review below
  const { requireOptionalNativeModule } = require("expo-modules-core") as typeof import("expo-modules-core");
  if (!requireOptionalNativeModule("ExpoStoreReview")) return null;
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- only once its native module is in this build
  return require("expo-store-review") as typeof import("expo-store-review");
}

onAppEvent("replyAsked", () => { wentWell = false; unanswered = true; });
onAppEvent("replyEnded", ({ whole }) => void noteReply(whole));
onAppEvent("replyRated", ({ up }) => noteThumb(up));
onAppEvent("newChatTapped", offerRating);

/** For tests: what is kept, and a new launch. */
export const ratingUseForTest = ratingUse;
export function resetRatingForTest(): void {
  unanswered = false;
  wentWell = false;
  if (waiting) clearTimeout(waiting);
  waiting = null;
}
