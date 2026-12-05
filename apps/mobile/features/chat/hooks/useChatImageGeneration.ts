import { useCallback } from "react";

import { useImageGeneration } from "@/features/images/hooks/useImageGeneration";
import { uploadSendAttachment } from "@/features/chat/hooks/useSendAttachment";
import type { PendingAttachment } from "@/features/attachments/model/attachments";
import { refusalCode, resolveChatError } from "@/features/chat/model/errorMessage";
import { AttachmentError, attachmentErrorMessage } from "@/features/attachments/model/attachmentErrors";
import { ApiRequestError } from "@/lib/api/errorBody";
import { isServerUnreachable } from "@/lib/api/deadline";
import { useAuthOptional } from "@/contexts/AuthContext";
import type { User } from "@/lib/api";
import { hasPlanFeature } from "@/lib/plan";
import { reportFailure } from "@/lib/sentry";

type Options = Omit<Parameters<typeof useImageGeneration>[0], "uploadReference" | "describeFailure"> & {
  isPaid: boolean;
};

/** A picture that failed before the API answered, in the phone's words. */
function localFailure(error: unknown, t: (key: string) => string): string {
  if (isServerUnreachable(error)) return t("chat.error_unreachable");
  return error instanceof AttachmentError ? attachmentErrorMessage(error, t) : t("chat.error_generic");
}

/** Image generation on the chat screen: the chat uploads its reference photo and words its failures. */
/** A picture's reference photo: no message goes with it, so none need be left. */
function uploadReferencePhoto(token: string, attachment: PendingAttachment) {
  return uploadSendAttachment(token, attachment, "reference");
}

/**
 * Whether the account is on a paid plan as the server has it now, read again for a picture
 * limit: a phone still holding a Pro that lapsed said "wait for tomorrow" and offered nothing
 * a Free account could buy. The read also puts the server's plan on screen; one that fails
 * keeps the phone's copy.
 */
async function paidNow(refreshUser: () => Promise<User | null>, held: boolean): Promise<boolean> {
  try {
    const account = await refreshUser();
    return account ? hasPlanFeature(account, "all_models") : held;
  } catch (error) {
    reportFailure("purchase_sync", error);
    return held;
  }
}

export function useChatImageGeneration({ isPaid, t, ...options }: Options) {
  const refreshUser = useAuthOptional()?.refreshUser;
  const describeFailure = useCallback(
    async (message: string, code: string | undefined, error: unknown) => {
      // The image service failed (its 502): the picture's own line, where its English showed.
      if (code === "upstream_failed") return { message: t("chat.image_gen_failed"), retryable: true };
      // Not the API's answer: no connection, or the reference photo's upload. Its English
      // showed on the card ("Could not reach the Recall server…", "ATTACHMENT_TOO_LARGE").
      if (!(error instanceof ApiRequestError)) return { message: localFailure(error, t), retryable: true };
      // Every daily_limit from the picture endpoint is the picture's own cap, worded by the plan
      // the server holds.
      const refusal = refusalCode(code, "image_generation");
      const paid = refusal === "image_daily_limit" && refreshUser ? await paidNow(refreshUser, isPaid) : isPaid;
      const resolved = resolveChatError({ message, code: refusal, isPaid: paid, t });
      // A spent allowance or a refused picture (the chat's quota and notice kinds) fails again.
      return { message: resolved.message, retryable: resolved.kind !== "quota" && resolved.kind !== "notice" };
    },
    [isPaid, refreshUser, t],
  );
  return useImageGeneration({ ...options, t, uploadReference: uploadReferencePhoto, describeFailure });
}
