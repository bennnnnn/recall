import {
  SECOND_OFFER_AFTER_MS,
  offerPlansAfterSignIn,
  takePlansOffer,
} from "@/features/billing/model/welcomePlans";

const mockFiles = new Map<string, string>();
jest.mock("@/lib/storage/filePrefs", () => ({
  prefFilePath: (name: string) => name,
  readPrefFile: async (path: string) => mockFiles.get(path) ?? null,
  writePrefFile: async (path: string, value: string) => {
    mockFiles.set(path, value);
  },
}));

/** 8 in the morning, the phone's time, on a day; ``hours`` later on it. */
const morning = new Date(2026, 10, 6, 8).getTime();
const at = (hours: number) => morning + hours * 60 * 60 * 1000;

beforeEach(() => mockFiles.clear());

it("offers the plans after the first answer, never before it, as the day's first", async () => {
  await offerPlansAfterSignIn();
  expect(await takePlansOffer("open", at(0))).toBeNull();
  expect(await takePlansOffer("chatted", at(0))).toBe("welcome");
  expect(await takePlansOffer("open", at(1))).toBeNull();
});

it("offers on the day's first open, and once more after a chat later that day", async () => {
  expect(await takePlansOffer("open", at(0))).toBe("nudge");
  expect(await takePlansOffer("open", at(5))).toBeNull();
  expect(await takePlansOffer("chatted", at(1))).toBeNull();
  expect(await takePlansOffer("chatted", at(0) + SECOND_OFFER_AFTER_MS)).toBe(
    "nudge",
  );
  // Twice a day at most.
  expect(await takePlansOffer("chatted", at(12))).toBeNull();
  expect(await takePlansOffer("open", at(13))).toBeNull();
});

// The file wrote "2026-11-6" before the day keys were padded: read as written, the day's
// offers started over.
it("reads a day the old file wrote unpadded as the same day", async () => {
  // The day's offers used up.
  mockFiles.set("recall.plans_offers.txt", `2026-11-6|9|${at(0)}|2026-11-6`);
  expect(await takePlansOffer("chatted", at(0) + SECOND_OFFER_AFTER_MS)).toBeNull();
});

it("starts again the next day", async () => {
  await takePlansOffer("open", at(0));
  expect(await takePlansOffer("open", at(24))).toBe("nudge");
});

it("consumes one offer when opening and completing a chat happen together", async () => {
  const offers = await Promise.all([
    takePlansOffer("open", at(0)),
    takePlansOffer("chatted", at(0)),
  ]);
  expect(offers).toEqual(["nudge", null]);
  expect(await takePlansOffer("open", at(1))).toBeNull();
});

it("keeps the day as every other day key on the phone spells it", async () => {
  // It was "2027-1-3" here and "2027-01-03" in to-dos and the export (lib/datetime/dayKey).
  await takePlansOffer("open", new Date(2027, 0, 3, 8).getTime());
  expect(mockFiles.get("recall.plans_offers.txt")?.split("|")[0]).toBe("2027-01-03");
});

it("does not consume a welcome offer when the screen becomes unavailable during the read", async () => {
  await offerPlansAfterSignIn();
  expect(await takePlansOffer("chatted", morning, () => false)).toBeNull();
  expect(await takePlansOffer("chatted", morning)).toBe("welcome");
});

it("shows the welcome while it is still due, before persistence can delay it", async () => {
  await offerPlansAfterSignIn();
  const present = jest.fn(() => {
    expect(mockFiles.get("recall.welcome_plans.txt")).toBe("1");
    expect(mockFiles.has("recall.plans_offers.txt")).toBe(false);
    return true;
  });
  await takePlansOffer("chatted", morning, present);
  expect(present).toHaveBeenCalledWith("welcome");
  expect(mockFiles.get("recall.welcome_plans.txt")).toBe("0");
  expect(await takePlansOffer("chatted", morning)).toBeNull();
});
