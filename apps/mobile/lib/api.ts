import { accountApi } from "@/features/account/api";
import { attachmentsApi } from "@/features/attachments/api";
import { chatsApi } from "@/features/chat/api";
import { imagesApi } from "@/features/images/api";
import { memoriesApi } from "@/features/memory/api";
import { sharingApi } from "@/features/sharing/api";
import { speechApi } from "@/features/speech/api";
import { todosApi } from "@/features/todos/api";
import { analyticsApi } from "@/lib/api/analytics";
import { discoverApi } from "@/lib/api/discover";
import { pushApi } from "@/features/notifications/api";

export type * from "@/lib/api/types";
export type { ProductEventName } from "@/lib/api/analytics";
export { attachmentRecordExists } from "@/features/attachments/api";
export type { AttachmentListItem } from "@/features/attachments/types";
export {
  agreeToAiDataSharing,
  loginWithApple,
  loginWithDev,
  loginWithEmail,
  loginWithGoogle,
} from "@/features/auth/api";
export { transcribeSpeech } from "@/features/speech/api";
export { chatWebSocketUrl, liveTalkWebSocketUrl } from "@/lib/api/connectivity";
export { setTokenRefreshHandler, setUnauthorizedHandler } from "@/lib/api/client";
export { logoutSession } from "@/lib/api/logout";
export { setConsentRequiredHandler } from "@/lib/api/consentRefusal";

export const api = {
  ...accountApi,
  ...analyticsApi,
  ...chatsApi,
  ...memoriesApi,
  ...sharingApi,
  ...discoverApi,
  ...todosApi,
  ...pushApi,
  ...attachmentsApi,
  ...imagesApi,
  ...speechApi,
};
