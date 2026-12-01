import type { User } from "@/lib/api/types";

/**
 * True when a signed-in account has not yet agreed to what Recall sends to outside
 * AI and search services (App Store 5.1.2(i), Play User Data): every new account, until
 * its one tap on the consent screen (a sign-in is not the agreement, features/auth/api.ts).
 * The server answers null until then. Undefined comes only from an older server or a
 * cold-start cache written before the field existed, and is let through so an
 * account that already agreed is never asked again while offline.
 */
export function needsAiDataConsent(
  user: Pick<User, "ai_data_consent_at"> | null | undefined,
): boolean {
  return user?.ai_data_consent_at === null;
}

const AI_CONSENT_ROUTE = "/consent";

// Sign-in screens are left by the root stack's guard once an account is in (AppStack.tsx),
// which opens the chat; the check runs there, not on the screens being left.
const ROUTES_WITHOUT_CONSENT_CHECK = new Set([AI_CONSENT_ROUTE, "/login", "/onboarding"]);

/** Where to send the app from ``pathname``: the consent screen, or nowhere. Covers
 * every signed-in route (chat, deep links, a notification tap), not just the chat. */
export function aiConsentRedirect(
  user: Pick<User, "ai_data_consent_at"> | null | undefined,
  pathname: string | null,
): typeof AI_CONSENT_ROUTE | null {
  if (!needsAiDataConsent(user)) return null;
  if (pathname !== null && ROUTES_WITHOUT_CONSENT_CHECK.has(pathname)) return null;
  return AI_CONSENT_ROUTE;
}
