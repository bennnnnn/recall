import type { Feedback, FeedbackDetail, FeedbackReason } from "@/lib/api/types";

/** The reasons sheet's rows after a thumbs down, in the order shown (`chat.feedback_reasons.*`). */
export const FEEDBACK_REASONS: readonly FeedbackReason[] = [
  "wrong",
  "no_answer",
  "unclear",
  "too_long",
  "unsafe",
  "other",
];

/** The longest note the sheet takes, as the API's `FEEDBACK_NOTE_MAX_CHARS`. */
export const FEEDBACK_NOTE_MAX_CHARS = 500;

/**
 * Rate a reply, and with a thumbs down say why (the sheet's reasons and note). False when the rating could not be sent (a
 * reply the server has not saved yet): the thumb stays as it was, and no sheet or thanks shows.
 */
export type RateReply = (messageId: string, feedback: Feedback, detail?: FeedbackDetail) => boolean;
