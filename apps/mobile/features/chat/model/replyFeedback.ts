import type { Feedback, FeedbackReason } from "@/lib/api/types";

/** The reasons sheet's rows after a thumbs down, in the order shown (`chat.feedback_reasons.*`). */
export const FEEDBACK_REASONS: readonly FeedbackReason[] = [
  "wrong",
  "no_answer",
  "too_long",
  "unclear",
  "unsafe",
  "other",
];

/**
 * Rate a reply, and with a thumbs down say why. False when the rating could not be sent (a
 * reply the server has not saved yet): the thumb stays as it was, and no sheet or thanks shows.
 */
export type RateReply = (messageId: string, feedback: Feedback, reason?: FeedbackReason) => boolean;
