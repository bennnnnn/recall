import React, { Suspense, useMemo } from "react";
import { StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { Icon } from "@/ui/icons/Icon";
import { CollapsibleMessageBody } from "@/features/chat/components/CollapsibleMessageBody";
import { ChatMessageImage } from "@/features/attachments/components/ChatMessageImage";
import { MarkdownContent } from "@/components/markdown/MarkdownContent";
import { LinkPreviewTrust } from "@/components/markdown/LinkPreviewTrust";
import { MathDraftPreview } from "@/features/chat/components/MathDraftPreview";
import { sentMessageShowsMathPreview } from "@/lib/math/keyboard/draftText";
import { documentStatusLabel } from "@/features/attachments/model/attachmentErrors";
import { useAttachmentIndexed } from "@/features/attachments/hooks/useAttachmentIndexed";
import { attachmentDisplayName, PASTED_TEXT_FILE_NAME } from "@/features/attachments/model/pastedText";
import { Message } from "@/lib/api";
import {
  fileLabelFromContentType,
  guessFileNameFromCaption,
  isPdfContentType,
  parseUserMessageContent,
} from "@/lib/messageAttachments";
import { messageListKey } from "@/lib/messageListLayout";
import { markdownItInstance } from "@/lib/markdown/parser";
import { shouldCollapseMessage } from "@/lib/markdown/messageFold";
import { withTypedLineBreaks } from "@/lib/markdown/typedLineBreaks";
import { displayMathToInline } from "@/lib/math/solutionBars";
import { sentScriptsAsMath } from "@/lib/math/typedScripts";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { IconSize } from "@/ui/icons/sizes";

// Async-split pdf.js (~1.4MB) off the chat cold path — same pattern as
// LazyHeavyRich / HtmlPreviewModal. Only a PDF attachment evaluates the vendor.
const ChatMessagePdfLazy = React.lazy(() =>
  import("@/features/attachments/components/ChatMessagePdf").then((m) => ({ default: m.ChatMessagePdf })),
);

type Props = {
  message: Message;
  /** Read with the text when a long press opens the message's actions. */
  actionsHint?: string;
};

/** Whether the text draws a link (markdown, or a bare address the parser links). */
function holdsLink(content: string): boolean {
  return markdownItInstance
    .parse(content, {})
    .some((token) => token.children?.some((child) => child.type === "link_open"));
}

export function UserMessageContent({ message, actionsHint }: Props) {
  const C = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(C), [C]);
  const parsed = useMemo(() => parseUserMessageContent(message.content), [message.content]);
  const hasImages = parsed.images.length > 0 || Boolean(message.local_image_uri);
  const localPdf =
    message.local_file_uri &&
    isPdfContentType(message.local_file_content_type ?? "application/pdf");
  // A scan's saved line names no type the parser reads: this phone's PDF copy is that file.
  const pdfFile =
    parsed.files.find((file) => isPdfContentType(file.contentType)) ??
    (localPdf ? parsed.files.find((file) => !file.contentType) : undefined);
  const showPdf = Boolean(pdfFile || localPdf);
  // A reopened message links only the file; its name comes from the server's attachment row.
  const { fileName: pdfUploadName } = useAttachmentIndexed(pdfFile?.attachmentId, message.id);
  const pdfFileName =
    message.local_file_name ??
    pdfUploadName ??
    guessFileNameFromCaption(parsed.caption, "document.pdf");
  const nonPdfFile = parsed.files.find((file) => file !== pdfFile && !isPdfContentType(file.contentType));
  const fileStatus = useAttachmentIndexed(nonPdfFile?.attachmentId, message.id);
  const nonPdfFileName = message.local_file_name ?? fileStatus.fileName;
  const nonPdfFileLabel =
    nonPdfFileName ? attachmentDisplayName(nonPdfFileName, t) : fileLabelFromContentType(nonPdfFile?.contentType, t);
  // A paste being sent has no marker in its text yet: it draws as its chip from the start.
  const fileChip = (parsed.hasFileAttachment || message.local_file_name === PASTED_TEXT_FILE_NAME) && !showPdf;
  const nonPdfFileStatus = documentStatusLabel(fileStatus, nonPdfFileLabel, t);
  const showCaption =
    parsed.caption.length > 0 &&
    !(showPdf && (parsed.caption === pdfFileName || parsed.caption.endsWith(".pdf")));
  const plainText =
    !hasImages && !showPdf && !parsed.hasFileAttachment ? message.content.trim() : "";
  const showTextBubble = showCaption || fileChip || plainText.length > 0;
  const bodyText = showCaption ? parsed.caption : plainText;
  const collapseText = shouldCollapseMessage(bodyText);
  // The text reads as one element with the actions hint; one with a link stays open for it.
  const textIsOneElement = useMemo(
    () => Boolean(actionsHint) && !holdsLink(bodyText),
    [actionsHint, bodyText],
  );

  return (
    <View style={s.column}>
      {parsed.images.map((image, index) => (
        <ChatMessageImage
          key={`${image.attachmentId ?? image.path}-${index}`}
          attachmentId={image.attachmentId}
          path={image.path}
          localUri={index === 0 ? message.local_image_uri : null}
          animatedReveal={false}
          previewFit="contain"
        />
      ))}
      {!parsed.images.length && message.local_image_uri ? (
        <ChatMessageImage localUri={message.local_image_uri} animatedReveal={false} previewFit="contain" />
      ) : null}

      {showPdf ? (
        <Suspense fallback={null}>
          <ChatMessagePdfLazy
            messageId={message.id}
            attachmentId={pdfFile?.attachmentId}
            path={pdfFile?.path}
            localUri={message.local_file_uri}
            fileName={pdfFileName}
          />
        </Suspense>
      ) : null}

      {showTextBubble ? (
        <CollapsibleMessageBody messageKey={messageListKey(message)} collapsible={collapseText} fadeColor={C.userBubble}>
          <View
            style={[s.textBubble, hasImages && s.textBubbleBelowImage]}
            accessible={textIsOneElement}
            accessibilityHint={textIsOneElement ? actionsHint : undefined}
          >
            {fileChip ? (
              <View
                style={s.fileChip}
                accessibilityLabel={nonPdfFileStatus}
              >
                <Icon name="file" size={IconSize.xs} color={C.primary} />
                <Text style={s.fileChipText} numberOfLines={1}>
                  {nonPdfFileStatus}
                </Text>
              </View>
            ) : null}
            {showCaption ? (
              <UserBubbleBody key={messageListKey(message)} content={parsed.caption} stored={message.content} />
            ) : plainText ? (
              <UserBubbleBody key={messageListKey(message)} content={plainText} stored={message.content} />
            ) : null}
          </View>
        </CollapsibleMessageBody>
      ) : null}
    </View>
  );
}

/** Keyed by its message: a list row reused for another message draws it afresh. */
function UserBubbleBody({ content, stored }: { content: string; stored: string }) {
  // Scripts the student typed in braces or on an operator (`lim_{x→9}`, `∑_{k=1}^{10}`) are
  // drawn as maths; a bare `x^2` is the markdown's own implicit maths.
  const inline = sentScriptsAsMath(displayMathToInline(content));
  if (sentMessageShowsMathPreview(inline)) {
    return <MathDraftPreview input={inline} showCaret={false} sent />;
  }
  // The user's own links may show a preview card; their line breaks stay as typed. Which
  // links are theirs is read off the stored message (lib/links/previewTrust.ts), where the
  // server's first marker ends what they typed: the drawn caption has lost the markers, so
  // a document's text holding a marker line of its own would pass as typed.
  return (
    <LinkPreviewTrust userText={stored}>
      <MarkdownContent content={withTypedLineBreaks(inline)} compact />
    </LinkPreviewTrust>
  );
}

function makeStyles(C: Theme) {
  return StyleSheet.create({
    // The row caps the width (MessageBubble userColumn): capping here too made
    // a sent message 82% of 88%, about 72% of the screen.
    column: {
      maxWidth: "100%",
      alignItems: "flex-end",
      gap: Space.xs,
    },
    textBubble: {
      backgroundColor: C.userBubble,
      borderRadius: Radius.bubble,
      paddingHorizontal: Space.sm,
      paddingVertical: Space.xs,
    },
    textBubbleBelowImage: {
      alignSelf: "flex-end",
    },
    fileChip: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xs,
      paddingHorizontal: 2,
      paddingVertical: 2,
    },
    // The bubble's own ink: secondary ink read under AA on some accents' dark bubbles.
    fileChipText: {
      ...Type.secondary,
      ...Weight.medium,
      color: C.userText,
    },
  });
}
