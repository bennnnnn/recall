/**
 * Share in a chat's menu (the chat's ⋮ and the drawer row): a public link to the chat as it
 * is now, handed to the OS share sheet with the chat's title. The first time on this phone it
 * says what a link shows (anyone holding it reads the chat; memory, files and other chats
 * stay private), and the answer is kept. A link that could not be made says so, with Retry only
 * when asking again can work (`shareRefusal`); a closed share sheet is not a failure. The chat
 * as a PDF is Export as PDF (features/chat/model/chatExport.ts).
 */
import i18n from "@/lib/i18n";
import { api } from "@/lib/api";
import { isGone } from "@/lib/api/gone";
import { SHARE_RETRYABLE, shareRefusal, type ShareRefusal } from "@/features/sharing/model/shareRefusal";
import { createFilePref } from "@/lib/storage/filePrefs";
import { isShareCancelled } from "@/lib/share/cancelled";
import { shareOneAtATime } from "@/lib/share/file";
import { presentLinkShareSheet } from "@/lib/share/text";
import { shareFailureKey } from "@/lib/share/unavailable";
import { confirmDialog } from "@/ui/overlay/dialogs";

/** Whether this phone was told what a shared link shows; the same for every account on it. */
const linkSharingExplained = createFilePref(
  "recall.share-link-explained.txt",
  (raw) => raw === "1",
  (explained) => (explained ? "1" : "0"),
);

/** What the screen shows while a link is made, and when it could not be. */
export type ShareLinkReport = {
  /** A link is being made (the screen's banner). */
  creating: () => void;
  /** It was made or failed: the banner goes. */
  settled: () => void;
  /** `key` is the i18n key of what went wrong; `retry` makes the link again, when it can. */
  failed: (key: string, retry: (() => void) | null) => void;
  /** The screen and account that asked are still on screen: nothing opens for one that is not. */
  current: () => boolean;
};

/** The first share on this phone asks first; later ones go straight to the link. */
async function linkSharingConfirmed(): Promise<boolean> {
  if (await linkSharingExplained.get()) return true;
  const confirmed = await confirmDialog({
    title: i18n.t("share.link_confirm_title"),
    message: i18n.t("share.link_confirm_body"),
    cancelLabel: i18n.t("common.cancel"),
    confirmLabel: i18n.t("common.share"),
  });
  if (confirmed) await linkSharingExplained.set(true);
  return confirmed;
}

/** Why the link was not made; a 404 reads the chat to tell a deleted chat from sharing off. */
async function refusalOf(token: string, chatId: string, error: unknown): Promise<ShareRefusal> {
  const refusal = shareRefusal(error);
  if (refusal !== "check_chat") return refusal ?? SHARE_RETRYABLE;
  try {
    await api.getChat(token, chatId);
    return { key: "share.link_unavailable", retry: false };
  } catch (readError) {
    // A chat deleted on another device has nothing to link to.
    return isGone(readError) ? { key: "chat.gone_toast", retry: false } : SHARE_RETRYABLE;
  }
}

export async function shareChatLink(
  token: string,
  chat: { id: string; title: string | null },
  report: ShareLinkReport,
): Promise<void> {
  if (!(await linkSharingConfirmed()) || !report.current()) return;
  const attempt = async (): Promise<void> => {
    report.creating();
    let url: string;
    try {
      url = (await api.createShareLink(token, chat.id)).url;
    } catch (error) {
      const refusal = await refusalOf(token, chat.id, error);
      report.settled();
      if (!report.current()) return;
      report.failed(refusal.key, refusal.retry ? () => void attempt() : null);
      return;
    }
    report.settled();
    if (!report.current()) return;
    try {
      const title = chat.title?.trim() || i18n.t("share.default_title");
      await shareOneAtATime(() => presentLinkShareSheet({ url, title }));
    } catch (error) {
      if (!isShareCancelled(error)) report.failed(shareFailureKey(error, "common.share_failed"), null);
    }
  };
  await attempt();
}
