import { Directory, File, Paths } from "expo-file-system";

import { AttachmentError } from "@/features/attachments/model/attachmentErrors";
import { OPENED_FILE_DIRECTORY } from "@/lib/accountFiles";

/** A failure this file works around, by kind only: a file system error can carry the file's path. */
function warn(stage: string, error: unknown): void {
  console.warn("[openedFile]", { stage, error: error instanceof Error ? error.name : typeof error });
}

export async function copyIntoCache(source: File, fileName: string): Promise<File> {
  const directory = new Directory(Paths.cache, OPENED_FILE_DIRECTORY);
  const extension = /\.([a-z0-9]+)$/i.exec(fileName)?.[1]?.toLowerCase();
  const unique = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  const copy = new File(directory, `opened-${unique}${extension ? `.${extension}` : ""}`);
  try {
    directory.create({ idempotent: true, intermediates: true });
    await source.copy(copy);
    return copy;
  } catch (error) {
    // The other app took its permission back, or the file went: the toast says Recall could not open it.
    warn("copy", error);
    try {
      if (copy.exists) copy.delete();
    } catch (cleanupError) {
      // The cache directory is swept anyway (lib/accountFiles.ts).
      warn("delete_partial_copy", cleanupError);
    }
    throw new AttachmentError("unreadable");
  }
}
