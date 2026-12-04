/**
 * A chat leaves Recall as a PDF from either chat menu (the chat's ⋮ and the drawer row).
 * A closed print or share sheet is not a failure.
 */
import type { Message } from "@/lib/api";
import { isShareCancelled } from "@/lib/share/cancelled";
import { shareOneAtATime } from "@/lib/share/file";
import { shareFailureKey } from "@/lib/share/unavailable";
import { NothingToExportError } from "@/features/chat/model/nothingToExport";

/** The i18n key of what went wrong, for the caller's own feedback. */
type Fail = (key: string) => void;

/** Every message of the chat, read when the export starts; it throws when the chat is gone. */
type Load = () => Promise<Message[]>;

/**
 * `preparing` shows until the PDF's share sheet opens (`ready`): the first export takes seconds.
 * A second export asked for meanwhile (the menu opens again) is not started, and says so.
 */
export async function exportChatAsPdf(
  title: string | null,
  load: Load,
  report: { preparing: () => void; ready: () => void; fail: Fail },
): Promise<void> {
  try {
    await shareOneAtATime(async () => {
      report.preparing();
      try {
        // MathJax and expo-print load when a PDF is asked for, not with the chat.
        const [messages, { exportConversationAsPdf }] = await Promise.all([
          load(),
          import("@/features/chat/model/exportMessagePdf"),
        ]);
        await exportConversationAsPdf(title, messages, report.ready);
      } catch (error) {
        report.ready();
        throw error;
      }
    });
  } catch (error) {
    if (isShareCancelled(error)) return;
    report.fail(
      error instanceof NothingToExportError ? "chat.export_pdf_empty" : shareFailureKey(error, "chat.export_pdf_failed"),
    );
  }
}
