import { Message } from "@/lib/api";
import i18n from "@/lib/i18n";
import { markdownToDocumentText, type DocumentBlock } from "@/lib/markdown/document";
import { isPdfContentType, parseUserMessageContent } from "@/lib/messageAttachments";
import { fenceAfterLine, type OpenFence } from "@/lib/fence/scan";

/**
 * What the user sent, as the chat shows it: their words, and each attachment by kind.
 * Never the server's markers (`[File: /attachments/…]`) or a file's extracted text.
 * A fence their words left open is closed before the attachment labels, which print as
 * text after it.
 */
function userTurnText(content: string): string {
  const parsed = parseUserMessageContent(content);
  const caption = withFencesClosed(parsed.caption);
  const attached = [
    ...parsed.images.map(() => i18n.t("share.attachment_photo")),
    ...parsed.files.map((file) =>
      isPdfContentType(file.contentType)
        ? i18n.t("share.attachment_pdf")
        : i18n.t("share.attachment_file"),
    ),
  ];
  if (attached.length === 0 && parsed.hasFileAttachment) {
    attached.push(i18n.t("share.attachment_file"));
  }
  return [caption, ...attached].filter((part) => part.trim()).join("\n");
}

/**
 * ``text`` with a code fence it left open closed at its end. A user's line is printed as they
 * wrote it, and a fence they never closed ("```py" sent alone) held every later turn of the
 * PDF, and its last lines, as code.
 */
function withFencesClosed(text: string): string {
  let open: OpenFence | null = null;
  for (const line of text.split("\n")) open = fenceAfterLine(open, line);
  return open ? `${text}\n${open.char.repeat(open.len)}` : text;
}

function blockLabel(block: DocumentBlock): string {
  return i18n.t(`share.block_${block}`);
}

/**
 * A chat's turns (no title) as markdown for the PDF. Each turn is signed by who wrote it:
 * "You", or the app's name.
 */
export function conversationMarkdownBody(messages: Message[]): string {
  return messages
    .filter((m) => m.role !== "system")
    .map((m) => {
      const user = m.role === "user";
      const text = user ? userTurnText(m.content) : markdownToDocumentText(m.content, blockLabel);
      if (!text) return "";
      const role = user ? i18n.t("share.role_user") : i18n.t("app.name");
      return `**${role}:**\n${text}`;
    })
    .filter(Boolean)
    .join("\n\n");
}
