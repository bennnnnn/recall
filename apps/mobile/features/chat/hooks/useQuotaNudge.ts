import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccountSession } from "@/contexts/accountSession";
import { useAuthOptional } from "@/contexts/AuthContext";
import { fetchTodayUsage } from "@/lib/cache/usageCache";
import { dayTokensSpent, dayUsedPercent, usageMessages } from "@/lib/quota";
import type { TurnUsage } from "@/features/chat/model/socketReduce";
import {
  dismissQuotaNudgeToday,
  quotaNudgeDismissedToday,
} from "@/features/chat/model/quotaNudgeDismissal";
import { utcDayKey } from "@/lib/datetime/dayKey";
import { useDismissWhenBack, useRefusedDay } from "@/features/chat/hooks/useRefusedDay";

// Show the upgrade nudge once the free user has used this much of today's quota.
const QUOTA_NUDGE_THRESHOLD_PCT = 80;

type Counted = { used: number; total: number };

type Options = {
  isPaid: boolean;
  /** The chat's error: one for the day's limit turns Send off until tomorrow. */
  chatError?: { kind?: string; outOfMessages?: boolean } | null;
  /** Takes that error down once Send is back (the next day, an upgrade): it no longer holds. */
  dismissChatError?: () => void;
};

/**
 * Decides whether to show a "you're nearing the free limit, go Pro" nudge, and whether the
 * day's limit has turned Send off. The nudge fires only for free users at/above the
 * threshold, and only once per day until dismissed; Pro's usage is never read for it: the
 * launch cache holds the plan this phone last saw, which may have changed since, so this
 * waits for the server's word on the plan (`profileValidated`). Send goes off on any plan
 * the server refuses for the day's limit (`useRefusedDay`), and on Free by its count or its spent tokens.
 *
 * `markRefusedDay` marks the day for a refusal said outside the chat's error (a picture's card
 * refused at the account's own ceiling); like a send refused there, it spends no message count.
 *
 * Today's usage is read once per account; after that each finished turn reports
 * the day's usage on its `done` (`applyTurnUsage`), so a turn costs no extra
 * request (code-health audit NET-14).
 */
export function useQuotaNudge({ isPaid, chatError = null, dismissChatError }: Options) {
  const { account, getToken } = useAccountSession();
  // The launch cache's plan is the last one seen: an upgrade or a lapse since shows after /auth/me.
  const planKnown = useAuthOptional()?.profileValidated ?? true;
  const { t } = useTranslation();
  const [show, setShow] = useState(false);
  const [usedPct, setUsedPct] = useState(0);
  const [usageAccount, setUsageAccount] = useState<string | null>(null);
  // The day's messages when the server counts them: the banner says how many are left.
  const [dayCount, setDayCount] = useState<Counted | null>(null);
  // The UTC day Free's message count ran out: Send is off until the next one.
  const [exhaustedDay, setExhaustedDay] = useState<string | null>(null);
  const [spentDay, setSpentDay] = useState<string | null>(null); // Free's tokens out, messages left
  // Turns at each UTC midnight passed while out, so the day's usage is read again.
  const [dayTurn, setDayTurn] = useState(0);

  const applyPercent = useCallback((pct: number, counted: Counted | null = null, spent = false) => {
    setUsedPct(pct);
    setDayCount(spent ? null : counted);
    if (counted && counted.used >= counted.total) setExhaustedDay(utcDayKey(new Date()));
    else setSpentDay(spent ? utcDayKey(new Date()) : null); // tokens handed back reopen the day
    if (pct >= QUOTA_NUDGE_THRESHOLD_PCT && !quotaNudgeDismissedToday()) {
      setShow(true);
    }
  }, []);

  useEffect(() => {
    const token = getToken();
    if (!account || !token || isPaid || !planKnown) {
      setShow(false);
      setExhaustedDay(null);
      setSpentDay(null);
      setDayCount(null); // A paid plan's banner never counts Free's messages.
      setUsageAccount(null);
      return;
    }
    let cancelled = false;
    void (async () => {
      // After a midnight the cached count is yesterday's: read the new day's.
      const usage = dayTurn > 0 ? await fetchTodayUsage(account, token, { force: true }) : await fetchTodayUsage(account, token);
      if (cancelled || !usage) return;
      applyPercent(dayUsedPercent(usage), usageMessages(usage), dayTokensSpent(usage));
      setUsageAccount(account);
    })();
    return () => {
      cancelled = true;
    };
  }, [account, getToken, isPaid, planKnown, applyPercent, dayTurn]);

  // A send the server refused for the day's limit, on any plan (`useRefusedDay`). Free's
  // refusal may be for tokens or messages: the transport uses the same code. Keep the last
  // measured count, and say the generic daily limit until usage confirms messages ran out.
  const refusedForDay = chatError?.outOfMessages === true;
  const { refusedDay, clearRefusal, refuseDay: markRefusedDay } = useRefusedDay({ isPaid, refused: refusedForDay });

  // Out for the day: at the next UTC midnight Send comes back and the new day's count is read,
  // with the chat left open and nothing else re-rendering it.
  const outDay = exhaustedDay ?? spentDay ?? refusedDay;
  useEffect(() => {
    if (!outDay) return;
    const timer = setTimeout(() => {
      setExhaustedDay(null);
      setSpentDay(null);
      clearRefusal();
      setDayCount(null);
      setUsageAccount(null);
      setShow(false);
      setDayTurn((turn) => turn + 1);
    }, msToNextUtcDay(new Date()) + 1_000);
    return () => clearTimeout(timer);
  }, [outDay, clearRefusal]);

  const applyTurnUsage = useCallback(
    (usage: TurnUsage) => {
      if (!account || isPaid || !planKnown || usage.daily_limit <= 0) return;
      applyPercent(dayUsedPercent(usage), usageMessages(usage), dayTokensSpent(usage));
    },
    [account, isPaid, planKnown, applyPercent],
  );

  const dismiss = useCallback(() => {
    dismissQuotaNudgeToday();
    setShow(false);
  }, []);

  // Out for today: Send is off until the next UTC day. Free runs out by its count, its spent
  // tokens or a refusal, any plan by a refusal.
  const today = utcDayKey(new Date());
  const outOfMessages = refusedDay === today || (!isPaid && planKnown && [exhaustedDay, spentDay].includes(today));
  useDismissWhenBack(outOfMessages, refusedForDay, dismissChatError);
  // The banner is for running low; out, the chat's own line says it (`ChatQuotaReply`): Free's
  // count used up, with when it comes back, or the day's limit with messages left (spent tokens, a refusal).
  const label = dayCount
    ? t("chat.quota_nudge_messages", { count: dayCount.total - dayCount.used })
    : t("chat.quota_nudge_body", { pct: usedPct });
  const outLabel = t(!isPaid && exhaustedDay === today ? "chat.quota_exceeded_free" : "chat.quota_exceeded_pro");
  const visible = show && !outOfMessages;
  const usageReady = account !== null && usageAccount === account;
  return { show: visible, usedPct, label, outLabel, dismiss, applyTurnUsage, outOfMessages, markRefusedDay, usageReady };
}

/** Milliseconds from `now` to the next UTC midnight: when the server's day, and its count, turn. */
function msToNextUtcDay(now: Date): number {
  const next = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1);
  return next - now.getTime();
}
