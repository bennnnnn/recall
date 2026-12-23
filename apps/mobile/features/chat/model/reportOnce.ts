import { reportFailure, type FailureArea } from "@/lib/sentry";

/**
 * One report for one action, however many of its reads fail: a chat's details and its page are
 * read apart, and an API that is down fails both (review of #3163).
 */
export function reportOnce(area: FailureArea): (error: unknown) => void {
  let reported = false;
  return (error) => {
    if (reported) return;
    reported = true;
    reportFailure(area, error);
  };
}
