import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccountSession } from "@/contexts/accountSession";
import { useAuthOptional } from "@/contexts/AuthContext";
import { fetchTodayUsage } from "@/lib/cache/usageCache";
import { dayUsedPercent, usageMessages } from "@/lib/quota";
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
  /** The chat's error: one for the day's messages turns Send off until tomorrow. */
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
 * the server refuses for the day's limit (`useRefusedDay`), and on Free by its count.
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
  // The day's messages when the server counts them: the banner says how many are left.
  const [dayCount, setDayCount] = useState<Counted | null>(null);
  // The UTC day Free's message count ran out: Send is off until the next one.
  const [exhaustedDay, setExhaustedDay] = useState<string | null>(null);
  // Turns at each UTC midnight passed while out, so the day's usage is read again.
  const [dayTurn, setDayTurn] = useState(0);

  const applyPercent = useCallback((pct: number, counted: Counted | null = null) => {
    setUsedPct(pct);
    setDayCount(counted);
    if (counted && counted.used >= counted.total) setExhaustedDay(utcDayKey(new Date()));
    if (pct >= QUOTA_NUDGE_THRESHOLD_PCT && !quotaNudgeDismissedToday()) {
      setShow(true);
    }
  }, []);

  /** A send the server refused for the day's messages: the next one waits for tomorrow. */
  const markExhausted = useCallback(() => {
    setExhaustedDay(utcDayKey(new Date()));
    setDayCount((counted) => (counted ? { used: counted.total, total: counted.total } : counted));
  }, []);

  useEffect(() => {
    const token = getToken();
    if (!account || !token || isPaid || !planKnown) {
      setShow(false);
      setExhaustedDay(null);
      setDayCount(null); // A paid plan's banner never counts Free's messages.
      return;
    }
    let cancelled = false;
    void (async () => {
      // After a midnight the cached count is yesterday's: read the new day's.
      const usage = dayTurn > 0 ? await fetchTodayUsage(account, token, { force: true }) : await fetchTodayUsage(account, token);
      if (cancelled || !usage) return;
      applyPercent(dayUsedPercent(usage), usageMessages(usage));
    })();
    return () => {
      cancelled = true;
    };
  }, [account, getToken, isPaid, planKnown, applyPercent, dayTurn]);

  // A send the server refused for the day's limit, on any plan (`useRefusedDay`). Only Free's
  // refusal for its messages spends the count: an account's spend ceiling, or Pro's own cap,
  // leaves "6 of 10 left" as it was (review of #2835).
  const refusedForMessages = chatError?.outOfMessages === true;
  const onRefused = !isPaid && chatError?.kind === "quota" ? markExhausted : noRefusalCount;
  const { refusedDay, clearRefusal, refuseDay: markRefusedDay } = useRefusedDay({ isPaid, refused: refusedForMessages, onRefused });

  // Out for the day: at the next UTC midnight Send comes back and the new day's count is read,
  // with the chat left open and nothing else re-rendering it.
  const outDay = exhaustedDay ?? refusedDay;
  useEffect(() => {
    if (!outDay) return;
    const timer = setTimeout(() => {
      setExhaustedDay(null);
      clearRefusal();
      setDayCount(null);
      setShow(false);
      setDayTurn((turn) => turn + 1);
    }, msToNextUtcDay(new Date()) + 1_000);
    return () => clearTimeout(timer);
  }, [outDay, clearRefusal]);

  const applyTurnUsage = useCallback(
    (usage: TurnUsage) => {
      if (!account || isPaid || !planKnown || usage.daily_limit <= 0) return;
      applyPercent(dayUsedPercent(usage), usageMessages(usage));
    },
    [account, isPaid, planKnown, applyPercent],
  );

  const dismiss = useCallback(() => {
    dismissQuotaNudgeToday();
    setShow(false);
  }, []);

  // Out for today: Send is off, and the chat says why in the thread (`ChatQuotaReply`; on Free
  // with the plans), closed or not. Free runs out by its count or a refusal, any plan by a refusal. The
  // next UTC day turns it back on.
  const today = utcDayKey(new Date());
  const refused = refusedDay === today;
  const outOfMessages = refused || (!isPaid && planKnown && exhaustedDay === today);
  useDismissWhenBack(outOfMessages, refusedForMessages, dismissChatError);
  // Out with messages still counted left (a spend ceiling): the refusal's words, not "6 left".
  const counted = dayCount && !(outOfMessages && dayCount.used < dayCount.total) ? dayCount : null;
  const label = counted
    ? t("chat.quota_nudge_messages", { count: counted.total - counted.used })
    : outOfMessages
      ? t(isPaid ? "chat.quota_exceeded_pro" : "chat.quota_exceeded_free")
      : t("chat.quota_nudge_body", { pct: usedPct });
  // The in-chat line while out: Free's count used up says so, with when it comes back; a
  // refusal with messages left (an account's spend ceiling, Pro's cap) says the day's limit.
  const outLabel = t(!isPaid && exhaustedDay === today ? "chat.quota_exceeded_free" : "chat.quota_exceeded_pro");
  return {
    show: show && !outOfMessages, usedPct, label, outLabel, dismiss, applyTurnUsage, outOfMessages, markExhausted,
    markRefusedDay,
  };
}

/** A refusal that spends no message count (`useQuotaNudge`'s `onRefused`). */
function noRefusalCount(): void {}

/** Milliseconds from `now` to the next UTC midnight: when the server's day, and its count, turn. */
function msToNextUtcDay(now: Date): number {
  const next = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1);
  return next - now.getTime();
}
