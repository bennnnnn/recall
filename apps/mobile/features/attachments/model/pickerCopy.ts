import { Platform } from "react-native";
import { requireOptionalNativeModule } from "expo-modules-core";
import { AttachmentError } from "@/features/attachments/model/attachmentErrors";
import { MAX_ATTACHMENT_BYTES, MAX_PICKED_IMAGE_BYTES } from "@/features/attachments/model/attachmentLimits";

type Picker = { copyPickedFileAsync?: (uri: string, limit: number, extension: string) => Promise<string | null> };

/** The picked name's extension (".pdf"), or "" for none the copy may take. */
function nameExtension(name: string | null | undefined): string {
  return /(\.[A-Za-z0-9]{1,8})$/.exec(name ?? "")?.[1]?.toLowerCase() ?? "";
}

/** Keep the platform picker copy for iOS security-scoped files and older binaries. */
export function boundedPickerCopy() {
  if (Platform?.OS !== "android") return null;
  const picker = requireOptionalNativeModule<Picker>("RecallOpenedDocument");
  if (!picker?.copyPickedFileAsync) return null;
  return async (asset: { uri: string; size?: number; name?: string | null }, image: boolean) => {
    // Large originals can shrink to an uploadable photo. Bound those inputs separately.
    const limit = image ? MAX_PICKED_IMAGE_BYTES : MAX_ATTACHMENT_BYTES;
    if (asset.size && asset.size > limit) throw new AttachmentError("too_large", limit);
    // A share of the draft keeps the type: Android named every copy "picked-NNN.tmp".
    const path = await picker.copyPickedFileAsync!(asset.uri, limit, nameExtension(asset.name)).catch(() => {
      throw new AttachmentError("unreadable");
    });
    if (!path) throw new AttachmentError("too_large", limit);
    return path;
  };
}
