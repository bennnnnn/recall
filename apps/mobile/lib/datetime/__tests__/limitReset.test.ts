import type { PhoneClock } from "@/lib/datetime/phoneClock";
import { refreshPhoneClock } from "@/lib/datetime/format";
import { limitResetTime, nextLimitReset } from "@/lib/datetime/limitReset";
import i18n, { ensureLocale } from "@/lib/i18n";

let mockPhone: PhoneClock = { timeZone: "UTC", hourCycle: "h12" };
jest.mock("@/lib/datetime/phoneClock", () => ({ readPhoneClock: () => mockPhone }));

/** ICU puts a narrow no-break space before AM/PM; compare words, not spacing. */
const plain = (text: string) => text.replace(/\s/g, " ");

function setZone(timeZone: string, hourCycle: PhoneClock["hourCycle"] = "h12"): void {
  mockPhone = { timeZone, hourCycle };
  refreshPhoneClock();
}

afterEach(async () => {
  setZone("UTC");
  await ensureLocale("en");
  jest.useRealTimers();
});

describe("when the daily limits renew", () => {
  it("is the next UTC midnight, whatever the time of the UTC day", () => {
    expect(nextLimitReset(new Date(Date.UTC(2026, 10, 30, 0, 0)))).toEqual(new Date(Date.UTC(2026, 11, 1)));
    expect(nextLimitReset(new Date(Date.UTC(2026, 11, 31, 23, 59)))).toEqual(new Date(Date.UTC(2027, 0, 1)));
  });

  it.each([
    // The server's midnight on each user's clock: never "tomorrow" for most of the world.
    ["America/New_York", "h12", "7:00 PM"],
    ["Asia/Kolkata", "h23", "05:30"],
    ["Africa/Addis_Ababa", "h12", "3:00 AM"],
  ] as const)("in %s it says %s", (zone, cycle, expected) => {
    setZone(zone, cycle);
    expect(plain(limitResetTime(new Date(Date.UTC(2026, 10, 30, 12))))).toBe(expected);
  });

  it("fills {{reset_time}} in the limit messages without the caller passing it", () => {
    jest.useFakeTimers({ now: new Date(Date.UTC(2026, 10, 30, 12)) });
    setZone("America/New_York");
    expect(plain(i18n.t("chat.voice_daily_limit"))).toBe("You've used today's voice input. It resets at 7:00 PM.");
    // Read as each string is formatted: a new zone says its own time at once.
    setZone("Europe/Paris", "h23");
    expect(plain(i18n.t("settings.usage_exhausted_paid"))).toBe("No messages left today — try again after 01:00.");
  });

  it("is said in the app's language", async () => {
    jest.useFakeTimers({ now: new Date(Date.UTC(2026, 10, 30, 12)) });
    setZone("Europe/Paris", "h23");
    await ensureLocale("fr");
    expect(plain(i18n.t("chat.voice_daily_limit"))).toBe("Vous avez utilisé la saisie vocale du jour. Elle se renouvelle à 1:00.");
  });
});
