import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { Image, type ImageLoadEventData } from "expo-image";
import { useTranslation } from "react-i18next";

import { Icon } from "@/ui/icons/Icon";
import { useFileShare } from "@/hooks/useFileShare";
import { useAccountSession } from "@/contexts/accountSession";
import { shareChatAttachment } from "@/features/attachments/model/downloadChatAttachment";
import { isServerAttachmentUri } from "@/features/attachments/model/serverAttachmentUri";
import {
  LazyAttachmentPdfViewer,
  LazyAttachmentTextViewer,
  LazyComposerImageEnlarge,
} from "@/features/attachments/components/LazyDraftAttachmentViewers";
import type { PendingAttachment } from "@/features/attachments/model/attachments";
import { attachmentDisplayName } from "@/features/attachments/model/pastedText";
import { fitAttachmentImage, type ImageSize } from "@/features/attachments/model/attachmentImageSize";
import { isReadableTextContentType } from "@/features/attachments/model/gallery";
import { isPdfContentType } from "@/lib/messageAttachments";
import { shareLocalFile } from "@/lib/share/file";
import { shareFailureKey } from "@/lib/share/unavailable";
import { alertDialog } from "@/ui/overlay/dialogs";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { IconSize } from "@/ui/icons/sizes";

// Mirror the rendered preview sizes instead of under-reserving the thread.
const IMAGE_PREVIEW_EXTRA = 120;
const FILE_PREVIEW_EXTRA = 56;

/** How much taller the composer is while this preview shows. */
export function composerAttachmentExtra(attachment: PendingAttachment | null): number {
  if (!attachment) return 0;
  return attachment.kind === "image" ? IMAGE_PREVIEW_EXTRA : FILE_PREVIEW_EXTRA;
}

type Props = {
  attachment: PendingAttachment;
  uploading?: boolean;
  onRemove: () => void;
};

/** Which viewer shows a picked file before it is sent: a PDF, readable text, or none. */
function fileViewer(contentType: string): "pdf" | "text" | null {
  if (isPdfContentType(contentType)) return "pdf";
  return isReadableTextContentType(contentType) ? "text" : null;
}

/**
 * A picked attachment can be seen before it is sent: the photo enlarges over the chat, a
 * PDF or a text file opens in its reader, from the file on the phone, or from the server's
 * copy for a Library document (its draft names that copy). The composer's thumbnail and file
 * row were not tappable at all.
 */
function PendingAttachmentViewer({ attachment, open, onClose }: {
  attachment: PendingAttachment;
  open: boolean;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const { sharing, share } = useFileShare();
  const { getToken } = useAccountSession();
  // Closing the viewer stops a share still downloading, as a chat's file card does: its sheet
  // never opens over the chat afterwards.
  const exportRun = useRef<AbortController | null>(null);
  useEffect(() => {
    if (!open) return;
    return () => exportRun.current?.abort();
  }, [open]);
  const { localUri, fileName, contentType } = attachment;
  if (attachment.kind === "image") {
    return <LazyComposerImageEnlarge visible={open} uri={localUri} onClose={onClose} />;
  }
  // A Library document travels by its server id: its draft names the API's copy, not a file on
  // the phone, so it is shared as a chat's file is (downloaded, named, held while it goes).
  const controller = new AbortController();
  const task = isServerAttachmentUri(localUri)
    ? () => {
      exportRun.current = controller;
      return shareChatAttachment({ uri: localUri, token: getToken(), fileName, contentType, signal: controller.signal });
    }
    : () => shareLocalFile(localUri, { title: fileName, mimeType: contentType });
  const onShare = () => {
    void share(task).catch((error: unknown) => {
      if (controller.signal.aborted) return;
      void alertDialog({ title: t(shareFailureKey(error, "common.share_failed")) });
    });
  };
  const props = { visible: open, onClose, localUri, fileName: attachmentDisplayName(fileName, t), onShare, sharing };
  const viewer = fileViewer(contentType);
  if (viewer === "pdf") return <LazyAttachmentPdfViewer {...props} />;
  return viewer === "text" ? <LazyAttachmentTextViewer {...props} /> : null;
}

export function ComposerAttachmentPreview({ attachment, uploading, onRemove }: Props) {
  const C = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(C), [C]);
  const [open, setOpen] = useState(false);
  const viewer = (
    <PendingAttachmentViewer attachment={attachment} open={open} onClose={() => setOpen(false)} />
  );

  if (attachment.kind === "image") {
    return (
      <>
        <ComposerImagePreview
          key={attachment.localUri}
          {...{ attachment, uploading, onRemove }}
          onOpen={() => setOpen(true)}
        />
        {viewer}
      </>
    );
  }

  if (attachment.pasted) {
    return (
      <PastedTextChip {...{ attachment, uploading, onRemove }} pasted={attachment.pasted} onOpen={() => setOpen(true)}>
        {viewer}
      </PastedTextChip>
    );
  }

  const canOpen = fileViewer(attachment.contentType) !== null;
  return (
    <View
      style={s.fileWrap}
      accessibilityLabel={uploading ? t("chat.sending") : undefined}
      accessibilityState={{ busy: Boolean(uploading) }}
    >
      <Pressable
        style={s.fileOpen}
        onPress={() => setOpen(true)}
        disabled={!canOpen}
        accessibilityRole={canOpen ? "button" : undefined}
        accessibilityLabel={
          isPdfContentType(attachment.contentType)
            ? t("chat.pdf_open_a11y", { fileName: attachment.fileName })
            : canOpen
              ? t("gallery.open_file_a11y")
              : attachment.fileName
        }
        testID="composer-file-open"
      >
        <View style={s.fileIcon}>
          <Icon name="file" size={IconSize.sm} color={C.primary} />
        </View>
        <Text style={s.fileName} numberOfLines={1}>
          {attachment.fileName}
        </Text>
      </Pressable>
      <FileChipEnd uploading={uploading} onRemove={onRemove} />
      {viewer}
    </View>
  );
}

/** The × that drops a file chip's draft, or the spinner while it uploads. */
function FileChipEnd({ uploading, onRemove }: Pick<Props, "uploading" | "onRemove">) {
  const C = useTheme();
  const { t } = useTranslation();
  return uploading ? (
    <ActivityIndicator size="small" color={C.primary} />
  ) : (
    <Pressable
      onPress={onRemove}
      hitSlop={13}
      accessibilityRole="button"
      accessibilityLabel={t("chat.remove_attachment_a11y")}
    >
      <Icon name="close-circle" size={IconSize.sm} color={C.textTertiary} />
    </Pressable>
  );
}

/**
 * Text pasted into the composer (pastedText.ts), shown as a file: its first words, then
 * "Pasted text" and its length. A tap reads the whole of it.
 */
function PastedTextChip({
  pasted,
  uploading,
  onRemove,
  onOpen,
  children,
}: Pick<Props, "uploading" | "onRemove"> & {
  pasted: NonNullable<PendingAttachment["pasted"]>;
  onOpen: () => void;
  children: ReactNode;
}) {
  const C = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(C), [C]);
  const length = t("chat.pasted_text_chars", { count: pasted.chars });
  return (
    <View
      style={[s.fileWrap, s.pastedWrap]}
      accessibilityLabel={uploading ? t("chat.sending") : undefined}
      accessibilityState={{ busy: Boolean(uploading) }}
      testID="composer-pasted-text"
    >
      <Pressable
        style={s.fileOpen}
        onPress={onOpen}
        accessibilityRole="button"
        accessibilityLabel={t("chat.pasted_text_open_a11y", { length })}
        testID="composer-file-open"
      >
        <View style={s.fileIcon}>
          <Icon name="file-text" size={IconSize.sm} color={C.primary} />
        </View>
        <View style={s.pastedLines}>
          <Text style={s.pastedPreview} numberOfLines={1}>
            {pasted.preview}
          </Text>
          <Text style={s.pastedMeta} numberOfLines={1}>
            {t("chat.pasted_text")} · {length}
          </Text>
        </View>
      </Pressable>
      <FileChipEnd uploading={uploading} onRemove={onRemove} />
      {children}
    </View>
  );
}

function ComposerImagePreview({
  attachment,
  uploading,
  onRemove,
  onOpen,
}: Props & { onOpen: () => void }) {
  const C = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(C), [C]);
  const bounds = { width: 88, height: 112 };
  const [decodedSize, setDecodedSize] = useState<ImageSize | null>(null);
  const size = (decodedSize && fitAttachmentImage(decodedSize, bounds)) || bounds;
  const onLoad = (event: ImageLoadEventData) => {
    const loaded = event.source;
    if (fitAttachmentImage(loaded, bounds)) {
      setDecodedSize({ width: loaded.width, height: loaded.height });
    }
  };
  return (
    <View
      style={[s.imageControls, { width: Math.max(size.width, Space.minTouch), height: Math.max(size.height, Space.minTouch) }]}
      accessibilityLabel={uploading ? t("chat.sending") : undefined}
      accessibilityState={{ busy: Boolean(uploading) }}
      testID="composer-image-controls"
    >
      <Pressable
        style={[s.imageWrap, size]}
        onPress={onOpen}
        accessibilityRole="button"
        accessibilityLabel={t("chat.image_view_a11y")}
        testID="composer-image-frame"
      >
        <Image
          source={{ uri: attachment.localUri }}
          style={s.image}
          contentFit="contain"
          cachePolicy="memory-disk"
          onLoad={onLoad}
          testID="composer-image-preview"
        />
        {uploading ? (
          <View style={s.uploadOverlay}>
            <ActivityIndicator color={C.onMedia} />
          </View>
        ) : null}
      </Pressable>
      <Pressable
        style={s.removeBtn}
        onPress={onRemove}
        accessibilityRole="button"
        accessibilityLabel={t("chat.remove_attachment_a11y")}
        disabled={uploading}
      >
        <View style={s.removeBtnCircle}>
          <Icon name="close" size={IconSize.xxs} color={C.text} />
        </View>
      </Pressable>
    </View>
  );
}

function makeStyles(C: Theme) {
  return StyleSheet.create({
    // Inset like the composer's text, which starts at the + glyph.
    imageControls: {
      marginBottom: Space.xs,
      marginLeft: Space.xs,
    },
    imageWrap: {
      borderRadius: Radius.bubble,
      overflow: "hidden",
      backgroundColor: C.surfaceAlt,
    },
    image: {
      width: "100%",
      height: "100%",
    },
    uploadOverlay: {
      ...StyleSheet.absoluteFill,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: C.scrim,
    },
    removeBtn: {
      position: "absolute",
      // 44×44 touch target; the visible 22px circle keeps its old center
      // (top/right 4 + 11) via the negative offsets.
      top: -7,
      right: -7,
      width: Space.minTouch,
      height: Space.minTouch,
      alignItems: "center",
      justifyContent: "center",
    },
    removeBtnCircle: {
      width: 22,
      height: 22,
      borderRadius: Radius.full,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: C.bg,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: C.border,
    },
    // A chip as wide as its name (a long one truncates), not a bar across the composer.
    fileWrap: {
      alignSelf: "flex-start",
      maxWidth: "100%",
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xs,
      marginBottom: Space.xs,
      marginHorizontal: Space.xs,
      paddingHorizontal: Space.sm,
      paddingVertical: Space.xs,
      borderRadius: Radius.md,
      backgroundColor: C.surfaceAlt,
    },
    fileOpen: { flexShrink: 1, flexDirection: "row", alignItems: "center", gap: Space.xs },
    fileIcon: {
      width: 32,
      height: 32,
      borderRadius: Radius.xs,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: C.primaryLight,
    },
    fileName: {
      flexShrink: 1,
      ...Type.compact,
      color: C.textSecondary,
    },
    // As wide as the composer: the first words fill the line. Two lines of text are 34pt
    // against the icon's 32, so the padding gives back the difference (FILE_PREVIEW_EXTRA).
    pastedWrap: { alignSelf: "stretch", paddingVertical: Space.xs - 1 },
    pastedLines: { flexShrink: 1, flexGrow: 1 },
    pastedPreview: { ...Type.compact, color: C.text },
    pastedMeta: { ...Type.meta, color: C.textSecondary },
  });
}
