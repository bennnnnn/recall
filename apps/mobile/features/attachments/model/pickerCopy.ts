import { Platform } from "react-native";
import { requireOptionalNativeModule } from "expo-modules-core";
import { AttachmentError } from "@/features/attachments/model/attachmentErrors";
import { MAX_ATTACHMENT_BYTES } from "@/features/attachments/model/attachmentLimits";

type Picker = { copyPickedFileAsync?: (uri: string, limit: number) => Promise<string | null> };

/** Keep the platform picker copy for iOS security-scoped files and older binaries. */
export function boundedPickerCopy() {
  if (Platform?.OS !== "android") return null;
  const picker = requireOptionalNativeModule<Picker>("RecallOpenedDocument");
  if (!picker?.copyPickedFileAsync) return null;
  return async (asset: { uri: string; size?: number }, image: boolean) => {
    // Large originals can shrink to an uploadable photo. Bound those inputs separately.
    const limit = image ? 64 * 1024 * 1024 : MAX_ATTACHMENT_BYTES;
    if (asset.size && asset.size > limit) throw new AttachmentError("too_large");
    const path = await picker.copyPickedFileAsync!(asset.uri, limit).catch(() => {
      throw new AttachmentError("unreadable");
    });
    if (!path) throw new AttachmentError("too_large");
    return path;
  };
}
