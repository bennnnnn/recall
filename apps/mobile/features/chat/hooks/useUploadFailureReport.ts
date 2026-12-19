import { useCallback } from "react";
import { useTranslation } from "react-i18next";

import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { attachmentErrorMessage, isAttachmentFailure } from "@/features/attachments/model/attachmentErrors";
import { gotNoAnswer, sayUnlessConnectionDown } from "@/lib/network/connectionLine";
import type { UpgradeSource } from "@/features/billing/components/UpgradeSheet";

/** The chat's error for a send refused for the day's messages (`useChatErrorHandlers`). */
const QUOTA_EXCEEDED_CODE = "quota_exceeded";

type Options = {
  /** The plan this phone holds: a full Library on Free offers the plans. */
  isPaid: boolean;
  /** The chat's error handler: a refusal for the day's messages is its banner. */
  onChatError: (message: string, code?: string) => void;
  openUpgrade: (source: UpgradeSource) => void;
};

/**
 * What a send's failed upload says (its draft and file are already back in the composer).
 *
 * - Refused for the day's messages (429 `quota_exceeded` at the presign: Free whose count here
 *   was stale, its messages used on another device): the same as a text send refused for the
 *   day, the chat's quota banner (Upgrade on Free), Send off and the plan read again
 *   (`useQuotaNudge`, `useRefusedDay`). It was a toast, with Send still on and no Upgrade.
 * - A full Library on Free: the server's own words offer more room with an upgrade, so the toast
 *   carries the plans' button beside deleting files, as the day's limits do.
 * - No answer with the connection down (offline, a gateway's 502–504 at the presign, a transfer
 *   that stalled): nothing pops up; the chat's offline card says so (`useOfflineRetry`).
 * - Anything else: the upload's toast.
 */
export function useUploadFailureReport({ isPaid, onChatError, openUpgrade }: Options) {
  const { t } = useTranslation();
  const feedback = useActionFeedbackOptional();
  return useCallback(
    (error: unknown) => {
      if (isAttachmentFailure(error, "messages_used")) {
        onChatError("", QUOTA_EXCEEDED_CODE);
        return;
      }
      if (!isPaid && isAttachmentFailure(error, "storage_full")) {
        feedback?.error(attachmentErrorMessage(error, t, { isPaid }), {
          action: { label: t("chat.quota_nudge_cta"), onPress: () => openUpgrade("other") },
        });
        return;
      }
      const say = () => feedback?.error(attachmentErrorMessage(error, t));
      const noAnswer = gotNoAnswer(error) || isAttachmentFailure(error, "unavailable") || isAttachmentFailure(error, "upload_failed");
      if (noAnswer) sayUnlessConnectionDown(say);
      else say();
    },
    [isPaid, onChatError, openUpgrade, feedback, t],
  );
}
