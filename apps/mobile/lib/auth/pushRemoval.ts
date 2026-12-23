import { tokenSubject } from "@/lib/auth/tokenSubject";

const pending = new Map<Promise<unknown>, { account: string | null; push: string }>();

/** The server removes a token by account and device. Finish old removals before
 * registering the same device again, without delaying interactive sign-in. */
export async function trackPushRemoval<T>(access: string, push: string, request: Promise<T>): Promise<T> {
  pending.set(request, { account: tokenSubject(access), push });
  try {
    return await request;
  } finally {
    pending.delete(request);
  }
}

export async function waitForPushRemoval(access: string, push: string): Promise<void> {
  const account = tokenSubject(access);
  const matching = [...pending].filter(([, old]) =>
    old.push === push && (!account || !old.account || old.account === account));
  await Promise.allSettled(matching.map(([request]) => request));
}
