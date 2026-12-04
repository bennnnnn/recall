import { Platform, Share } from "react-native";

import { isShareCancelled } from "@/lib/share/cancelled";

/**
 * Open the OS share sheet with a link. iOS takes the link as the one item, so Copy copies
 * the link and Messages and Mail show its preview (the page's own title), with the title as
 * the mail's subject: given the title as a message beside it, Copy put only the title on
 * the clipboard (QA walk, 2026-12-02). Android has one text field, so the link goes on the
 * line after the title.
 */
export async function presentLinkShareSheet(options: { url: string; title?: string | null }): Promise<void> {
  const title = options.title?.trim() || undefined;
  try {
    if (Platform.OS === "ios") {
      await Share.share({ url: options.url }, { subject: title });
    } else {
      await Share.share(
        { message: title ? `${title}\n${options.url}` : options.url, ...(title ? { title } : {}) },
        { dialogTitle: title },
      );
    }
  } catch (error) {
    if (isShareCancelled(error)) return;
    throw error;
  }
}
