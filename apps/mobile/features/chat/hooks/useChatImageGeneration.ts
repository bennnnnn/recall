import { PictureScreenActive } from "@/features/images/model/pictureVisibility";
import { useCallback, useContext } from "react";

import { useImageGeneration } from "@/features/images/hooks/useImageGeneration";
import { uploadSendAttachment } from "@/features/chat/hooks/useSendAttachment";
import type { PendingAttachment } from "@/features/attachments/model/attachments";
import { refusalCode, resolvePictureRefusal } from "@/features/chat/model/errorMessage";
import { AttachmentError, attachmentErrorMessage } from "@/features/attachments/model/attachmentErrors";
import { ApiRequestError } from "@/lib/api/errorBody";
import { isServerUnreachable } from "@/lib/api/deadline";
import { useAuthOptional } from "@/contexts/AuthContext";
import type { User } from "@/lib/api";
import { hasPlanFeature } from "@/lib/plan";
import { useLatestRef } from "@/lib/latestRef";
import { reportFailure } from "@/lib/sentry";
import { noAnswerKey } from "@/lib/network/connectionLine";

type Options = Omit<Parameters<typeof useImageGeneration>[0], "uploadReference" | "describeFailure"> & {
  isPaid: boolean;
  /** The server refused a picture for the account's own day (`user_spend_cap`): Send waits for
   * tomorrow, as after a send it refused the same way (`useQuotaNudge`'s `markRefusedDay`). */
  onDayRefused?: () => void;
};

/** A picture that failed before the API answered, in the phone's words; no answer checks the
 * connection first (`noAnswerKey`). */
async function localFailure(error: unknown, t: (key: string) => string): Promise<string> {
  if (isServerUnreachable(error)) return t(await noAnswerKey());
  return error instanceof AttachmentError ? attachmentErrorMessage(error, t) : t("chat.image_gen_failed");
}

/** Image generation on the chat screen: the chat uploads its reference photo and words its failures. */
/** A picture's reference photo: no message goes with it, so none need be left. */
function uploadReferencePhoto(token: string, attachment: PendingAttachment, signal: AbortSignal) {
  return uploadSendAttachment(token, attachment, "reference", { signal });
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
    reportFailure("plan_reread", error);
    return held;
  }
}

export function useChatImageGeneration({ isPaid, t, onDayRefused, ...options }: Options) {
  const refreshUser = useAuthOptional()?.refreshUser;
  const onDayRefusedRef = useLatestRef(onDayRefused);
  const describeFailure = useCallback(
    async (message: string, code: string | undefined, error: unknown) => {
      // Not the API's answer: no connection, or the reference photo's upload. Its English
      // showed on the card ("Could not reach the Recall server…", "ATTACHMENT_TOO_LARGE").
      if (!(error instanceof ApiRequestError)) return { message: await localFailure(error, t), retryable: true };
      // Every daily_limit from the picture endpoint is the picture's own cap, worded by the plan
      // the server holds.
      const limit = refusalCode(code, "image_generation") === "image_daily_limit";
      const paid = limit && refreshUser ? await paidNow(refreshUser, isPaid) : isPaid;
      const refusal = resolvePictureRefusal({ message, code, isPaid: paid, t });
      // The account's own ceiling left Send on: each send after it was refused again.
      if (refusal.outOfMessages) onDayRefusedRef.current?.();
      return { message: refusal.message, retryable: refusal.retryable };
    },
    [isPaid, refreshUser, t, onDayRefusedRef],
  );
  const focused = useContext(PictureScreenActive);
  return useImageGeneration({ ...options, visible: focused && options.visible, t, uploadReference: uploadReferencePhoto, describeFailure });
}
