import { formatDate } from "@/lib/datetime/format";

/**
 * When the daily allowances renew: the server's day turns over at UTC midnight
 * (`utcDayKey`), which is not the user's midnight. "Try again tomorrow" was wrong for most
 * of the world (in New York the day's messages come back at 7 PM), so the limit messages
 * say this time on the user's own clock instead.
 */
export function nextLimitReset(now: Date = new Date()): Date {
  return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1));
}

/** The next renewal on the user's clock ("7:00 PM", "19:00"). */
export function limitResetTime(now: Date = new Date()): string {
  return formatDate(nextLimitReset(now), "time");
}

/**
 * The value of `{{reset_time}}` in every string, read as each string is formatted (i18next
 * spreads `defaultVariables` into each call's values, so the getter runs then): a limit
 * message says the renewal's time without each caller passing it.
 */
export const LIMIT_RESET_VARIABLES: { readonly reset_time: string } = {
  get reset_time() {
    return limitResetTime();
  },
};
