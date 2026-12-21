import type { Usage } from "@/lib/api";
import type { Translate } from "@/lib/i18n/translate";

/** The day's count as GET /usage/today gives it, or a turn's `done` (which has no `remaining`). */
type DayCount = Pick<Usage, "daily_limit" | "used_tokens" | "messages_used" | "daily_messages"> &
  Partial<Pick<Usage, "remaining">>;

export function usageUsedTokens(usage: DayCount): number {
  if (usage.used_tokens != null) return usage.used_tokens;
  return Math.max(0, usage.daily_limit - (usage.remaining ?? usage.daily_limit));
}

export function usageUsedPercent(usage: DayCount): number {
  if (usage.daily_limit <= 0) return 0;
  return Math.min(100, (usageUsedTokens(usage) / usage.daily_limit) * 100);
}

export function usageRemainingPercent(usage: Usage): number {
  if (usage.daily_limit <= 0) return 0;
  return Math.max(0, Math.min(100, (usage.remaining / usage.daily_limit) * 100));
}

/** The day's messages as used and offered, or null from a server that counts only tokens. */
export function usageMessages(usage: DayCount): { used: number; total: number } | null {
  const total = usage.daily_messages ?? 0;
  return total > 0 ? { used: Math.min(total, usage.messages_used ?? 0), total } : null;
}

/**
 * The day's tokens are spent: the server refuses the next turn whatever message count is left
 * (`reserve_turn_quota`). A turn's `done` has no `remaining`: its used tokens say it.
 */
export function dayTokensSpent(usage: DayCount): boolean {
  if (usage.daily_limit <= 0) return false;
  return usage.remaining !== undefined ? usage.remaining <= 0 : usageUsedTokens(usage) >= usage.daily_limit;
}

/** The share of the day used, a whole 0 to 100: by messages when the server counts them. */
export function dayUsedPercent(usage: DayCount): number {
  const messages = usageMessages(usage);
  if (messages) return Math.round(Math.min(100, (messages.used / messages.total) * 100));
  return Math.round(usageUsedPercent(usage));
}

export function formatUsageSummary(
  usage: Usage,
  isPaid: boolean,
  t: Translate,
): string {
  // A plan with no daily message cap (Pro) shows no count; only its hidden cost guard stops a day.
  if (usage.messages_unlimited) {
    return usage.remaining <= 0 ? t("settings.usage_exhausted_paid") : t("settings.usage_unlimited");
  }
  const exhausted = isPaid ? "settings.usage_exhausted_paid" : "settings.usage_exhausted";
  const messages = usageMessages(usage);
  if (messages && messages.used >= messages.total) return t(exhausted);
  // The day's tokens stand behind its messages: once spent, the server refuses the next turn
  // whatever count is left (`reserve_turn_quota`). "3 of 10 left" would be untrue, and so would
  // "no messages left": it says the day's limit, as the chat does (`chat.quota_exceeded_pro`).
  if (dayTokensSpent(usage)) return t("settings.usage_exhausted_paid");
  if (messages) return t("settings.usage_messages_left", { left: messages.total - messages.used, total: messages.total });
  if (usage.remaining <= 0) return t(exhausted);
  const pct = Math.round(usageRemainingPercent(usage));
  return isPaid ? t("settings.usage_left_paid", { pct }) : t("settings.usage_left", { pct });
}
