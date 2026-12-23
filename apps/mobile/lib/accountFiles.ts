import { cacheDirectory, deleteAsync, getInfoAsync, makeDirectoryAsync, readDirectoryAsync } from "expo-file-system/legacy";

import { scheduleIdleTask } from "@/lib/scheduleIdle";

/**
 * Files in the cache directory that hold one account's content. Each writer names
 * its file with its prefix here, so sign-out can find every one, including those
 * left by an earlier app run.
 */
const ACCOUNT_FILE_PREFIX = {
  /** Settings → Data controls: the whole account export (chats, memories). */
  export: "raylem-export-",
  /** A chat's HTML opened in the system browser, as earlier versions wrote it; it now goes in a share folder. */
  htmlPreview: "recall-preview-",
  /** A reply read aloud; deleted after it plays, unless the app stopped first. */
  speech: "recall-tts-",
  /**
   * A folder holding one shared file under its own name; the app it went to may still read
   * it after the sheet closes, so a later share sweeps it once it is old.
   */
  share: "recall-share-",
} as const;

/**
 * A file URI for `name` in `directory`. The legacy file system reads its URIs as URLs, so a
 * name with a space, an accent or "#" must be percent-encoded, or iOS refuses it.
 */
function fileUri(directory: string, name: string): string {
  return `${directory}${encodeURIComponent(name)}`;
}

/**
 * A new file for `kind` in the cache directory; the caller has checked the directory exists.
 * `stem` names it after the prefix when a person sees the name (a share sheet), else the time.
 */
export function newAccountFile(
  kind: keyof typeof ACCOUNT_FILE_PREFIX,
  extension: string,
  stem: string = String(Date.now()),
): string {
  return `${cacheDirectory}${ACCOUNT_FILE_PREFIX[kind]}${stem}.${extension}`;
}

/** An hour: a share folder older than this is swept by a later share, long past any app still reading it. */
const SHARE_COPY_MAX_AGE_MS = 60 * 60_000;

/** Characters a file system refuses in a name, and control characters. */
const UNSAFE_NAME = /[\\/:*?"<>|\u0000-\u001f]+/g;

/** A shared name keeps to this many code points, counted whole. */
const DOCUMENT_NAME_MAX_CHARS = 80;

/**
 * The name a document goes out under (`Spanish verbs.pdf`): its title, safe for any file system.
 * A long title is cut by whole code points: cut by UTF-16 units, an emoji at the cut was split
 * in half, and encoding the file's URI threw (URIError), so the share failed.
 */
export function documentFileName(title: string, extension: string): string {
  const cleaned = title
    .replace(new RegExp(`\\.${extension}$`, "i"), "")
    .replace(UNSAFE_NAME, " ")
    .replace(/\s+/g, " ")
    .trim();
  const base = Array.from(cleaned).slice(0, DOCUMENT_NAME_MAX_CHARS).join("").trim();
  return `${base || "Raylem"}.${extension}`;
}

/** A new, empty-named folder for `kind` in the cache directory: `recall-share-<ms>-<n>/`. */
export function newAccountFolder(kind: keyof typeof ACCOUNT_FILE_PREFIX): string {
  return `${cacheDirectory}${ACCOUNT_FILE_PREFIX[kind]}${Date.now()}-${Math.floor(Math.random() * 1e6)}/`;
}

/** `name` inside a folder from `newAccountFolder`, percent-encoded as `fileUri` explains. */
export function fileInFolder(folder: string, name: string): string {
  return fileUri(folder, name);
}

/**
 * Where a file is shared under its own name ("Spanish verbs.txt"): a new share folder, made
 * after sweeping those older than an hour (the app it went to may still be reading one);
 * sign-out deletes the rest.
 */
export async function newShareFile(name: string): Promise<{ folder: string; file: string }> {
  if (!cacheDirectory) throw new Error("share_no_cache");
  await sweepAccountFolders("share", SHARE_COPY_MAX_AGE_MS);
  const folder = newAccountFolder("share");
  await makeDirectoryAsync(folder, { intermediates: true });
  return { folder, file: fileInFolder(folder, name) };
}

/**
 * Delete `kind`'s folders made more than `maxAgeMs` ago, or dated that far ahead (the clock was
 * set back since); sign-out deletes the rest.
 */
export async function sweepAccountFolders(kind: keyof typeof ACCOUNT_FILE_PREFIX, maxAgeMs: number): Promise<void> {
  const cache = cacheDirectory;
  if (!cache) return;
  const prefix = ACCOUNT_FILE_PREFIX[kind];
  const now = Date.now();
  const old = (await filesIn(cache)).filter((name) => {
    if (!name.startsWith(prefix)) return false;
    const made = Number.parseInt(name.slice(prefix.length), 10);
    return Number.isFinite(made) && Math.abs(now - made) > maxAgeMs;
  });
  // One folder that fails to go leaves the rest to go.
  await Promise.allSettled(old.map((name) => deleteAsync(fileUri(cache, name), { idempotent: true })));
}

/** expo-print writes every PDF (chat exports) here, on iOS and Android alike. */
const PRINTED_PDF_DIRECTORY = "Print/";

/** A PDF named for the person (`Spanish verbs.pdf`), beside expo-print's own; sign-out clears both. */
export function namedPdfFile(name: string): string | null {
  return cacheDirectory ? fileUri(`${cacheDirectory}${PRINTED_PDF_DIRECTORY}`, name) : null;
}
/**
 * expo-sharing (iOS) links a file it shares with a declared type here, under that type's
 * extension, and clears it only on a later share or app start.
 */
const SHARE_STAGING_DIRECTORY = "expo-sharing-tmp/";
/** expo-audio writes each voice recording here (iOS, Android): `recording-<id>.m4a`. */
const RECORDING_DIRECTORIES = ["ExpoAudio/", "Audio/"] as const;
const RECORDING_PREFIX = "recording-";

/**
 * Where a file another app opened in Recall (Open in, Open with, Share) is copied for
 * the composer (features/attachments/model/openedDocumentCopy.ts), and a Library item
 * (image, document or paste) used in chat gets its private copy (pendingFromLibraryItem.ts), both through
 * composerFileCopy.ts.
 */
export const OPENED_FILE_DIRECTORY = "OpenedFiles";

/**
 * Where text pasted into the composer is written as a file to send
 * (features/attachments/model/pastedText.ts).
 */
export const PASTED_TEXT_DIRECTORY = "PastedText";

/**
 * The copy of each photo or file picked (expo-image-picker, expo-document-picker, or the
 * bounded Android picker copy, OpenedDocumentModule.kt), each re-encode or crop
 * (expo-image-manipulator: composer photos, scanner crops, profile photos), each file opened
 * in Recall from another app or used in chat from Library, and each long paste sent as a
 * file. Every file in them is one the person chose.
 */
const PICKER_COPY_DIRECTORIES = [
  "ImagePicker/", "DocumentPicker/", "ImageManipulator/", `${OPENED_FILE_DIRECTORY}/`, `${PASTED_TEXT_DIRECTORY}/`,
] as const;
/** A week: long past any pick a new run could still be handed. */
const PICKER_COPY_MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000;

const PREFIXES: readonly string[] = Object.values(ACCOUNT_FILE_PREFIX);

async function filesIn(directory: string): Promise<string[]> {
  return readDirectoryAsync(directory).catch(() => [] as string[]);
}

async function pickerCopies(cache: string): Promise<string[]> {
  const directories = PICKER_COPY_DIRECTORIES.map((directory) => `${cache}${directory}`);
  const listed = await Promise.all(directories.map(filesIn));
  return listed.flatMap((names, index) => names.map((name) => fileUri(directories[index]!, name)));
}

/** Sign-out: delete every file above, so nothing of this account stays on the phone. */
export async function deleteAccountFiles(): Promise<void> {
  const cache = cacheDirectory;
  if (!cache) return;
  const pdfs = `${cache}${PRINTED_PDF_DIRECTORY}`;
  const recordingDirs = RECORDING_DIRECTORIES.map((directory) => `${cache}${directory}`);
  const [names, printed, picked, ...recordings] = await Promise.all([
    filesIn(cache), filesIn(pdfs), pickerCopies(cache), ...recordingDirs.map(filesIn),
  ]);
  const paths = [
    ...names.filter((name) => PREFIXES.some((prefix) => name.startsWith(prefix))).map((name) => fileUri(cache, name)),
    ...printed.filter((name) => name.toLowerCase().endsWith(".pdf")).map((name) => fileUri(pdfs, name)),
    ...picked,
    `${cache}${SHARE_STAGING_DIRECTORY}`,
    // A recording a crash or a kill left behind (each is deleted once sent, LEAK-04).
    ...recordings.flatMap((files, index) =>
      files.filter((name) => name.startsWith(RECORDING_PREFIX)).map((name) => fileUri(recordingDirs[index]!, name))),
  ];
  await Promise.allSettled(paths.map((path) => deleteAsync(path, { idempotent: true })));
}

/**
 * List picker copies before the first pick. Check dates and remove week-old copies at idle.
 * A sent photo's copy draws its bubble (and its viewer) for as long as the chat is
 * open, so a send never deletes it; a new run holds none of them (the chat file
 * keeps no local preview). Only inspect the original paths: a Files pick's copy keeps the
 * original's date on iOS, so a fresh one can look old.
 */
export async function sweepOldPickerCopies(now: number = Date.now()): Promise<void> {
  const cache = cacheDirectory;
  if (!cache) return;
  const copies = await pickerCopies(cache);
  if (!copies.length) return;
  // Snapshot paths before the picker can open. Defer the per-file stats and deletes.
  await new Promise<void>((resolve) => scheduleIdleTask(resolve));
  const old = await Promise.all(copies.map(async (path) => {
    const info = await getInfoAsync(path).catch(() => null);
    // Legacy file info reports seconds.
    return info?.exists && now - (info.modificationTime ?? 0) * 1000 > PICKER_COPY_MAX_AGE_MS ? path : null;
  }));
  const stale = old.filter((path): path is string => path !== null);
  await Promise.allSettled(stale.map((path) => deleteAsync(path, { idempotent: true })));
}
