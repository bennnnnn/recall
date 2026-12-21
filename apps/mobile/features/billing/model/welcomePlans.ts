/**
 * When a free account is offered the plans without asking:
 * - once after the first sign-in on this phone, when its first answer is in, so the plans
 *   come after the user has seen what Recall does (the landing asks for it when it is finished);
 * - on the first open of each day, and once more that day after a chat, ``SECOND_OFFER_AFTER_MS``
 *   after the first, so at most twice a day;
 * The chat's daily limit uses an explicit Upgrade button, never an automatic offer.
 * Device preferences like onboarding (`lib/onboarding.ts`), read from their files each time,
 * so no account's data is kept here.
 */
import { localDayKey } from "@/lib/datetime/dayKey";
import { prefFilePath, readPrefFile, writePrefFile } from "@/lib/storage/filePrefs";

const WELCOME_FILE = "recall.welcome_plans.txt";
/** "day|shown|lastAt": the day's automatic offers. */
const OFFERS_FILE = "recall.plans_offers.txt";

/** The wait between the day's first offer and its second, which only a chat brings. */
export const SECOND_OFFER_AFTER_MS = 4 * 60 * 60 * 1000;
const OFFERS_A_DAY = 2;

type PlansOffer = "welcome" | "nudge";
/** The app was opened or came back, or a reply just finished. */
export type OfferMoment = "open" | "chatted";

type Offers = { day: string; shown: number; lastAt: number };

/**
 * A day as `localDayKey` writes it. Files from before it wrote "2026-11-8"; read as written,
 * that day's offers counted from zero again.
 */
function paddedDay(day: string): string {
  const parts = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(day);
  return parts ? `${parts[1]}-${parts[2]!.padStart(2, "0")}-${parts[3]!.padStart(2, "0")}` : day;
}

async function readOffers(): Promise<Offers> {
  const [day = "", shown = "", lastAt = ""] = (
    (await readPrefFile(prefFilePath(OFFERS_FILE))) ?? ""
  ).split("|");
  const count = (text: string) =>
    Number.isFinite(Number(text)) ? Number(text) : 0;
  return { day: paddedDay(day), shown: count(shown), lastAt: count(lastAt) };
}

async function writeOffers(offers: Offers): Promise<void> {
  const { day, shown, lastAt } = offers;
  await writePrefFile(
    prefFilePath(OFFERS_FILE),
    [day, shown, lastAt].join("|"),
  );
}

/**
 * Each offer reads and writes the file in turn: an app-open and a completed reply can
 * arrive together, and must not both consume the same offer.
 */
let pending: Promise<unknown> = Promise.resolve();

function inTurn<T>(work: () => Promise<T>): Promise<T> {
  const done = pending.then(work);
  // The next offer waits for this one to settle; its caller still gets any error.
  pending = Promise.allSettled([done]);
  return done;
}

export async function offerPlansAfterSignIn(): Promise<void> {
  await writePrefFile(prefFilePath(WELCOME_FILE), "1");
}

/** Present synchronously after the last read. Only a displayed offer consumes
 * its slot, even if navigation or composition starts during the writes. */
export function takePlansOffer(
  moment: OfferMoment,
  now: number = Date.now(),
  present: (offer: PlansOffer) => boolean = () => true,
): Promise<PlansOffer | null> {
  return inTurn(() => nextPlansOffer(moment, now, present));
}

async function nextPlansOffer(
  moment: OfferMoment,
  now: number,
  present: (offer: PlansOffer) => boolean,
): Promise<PlansOffer | null> {
  const welcome = prefFilePath(WELCOME_FILE);
  const stored = await readOffers();
  const day = localDayKey(new Date(now));
  const offers = stored.day === day ? stored : { ...stored, day, shown: 0 };
  const firstReply = (await readPrefFile(welcome)) === "1";
  if (firstReply) {
    // Before the first answer, nothing is offered: no plans ahead of any value.
    if (moment !== "chatted" || !present("welcome")) return null;
    await Promise.all([
      writePrefFile(welcome, "0"),
      writeOffers({ ...offers, shown: 1, lastAt: now }),
    ]);
    return "welcome";
  }
  const first = offers.shown === 0;
  const second =
    moment === "chatted" &&
    offers.shown < OFFERS_A_DAY &&
    now - offers.lastAt >= SECOND_OFFER_AFTER_MS;
  if ((!first && !second) || !present("nudge")) return null;
  await writeOffers({ ...offers, shown: offers.shown + 1, lastAt: now });
  return "nudge";
}
