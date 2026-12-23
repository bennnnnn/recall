import { queueComposerAttachment } from "@/features/attachments/model/pendingComposerAttachment";
import { COMPOSER_NEW_THREAD_KEY } from "@/features/chat/model/composerThreadDraft";
import type { PendingSend } from "@/features/chat/model/sendLogic";

/** The longest a turn waits for the opened chat's page; then it goes out anyway. */
export const OPENED_PAGE_WAIT_MS = 4_000;

/** The composer a held turn's text goes back to, by thread (`ComposerDraftContext`). */
type DraftHome = {
  stashFailedDraftForThread: (thread: string, text: string) => void;
};

/** A send or regeneration waiting for the page. */
type Waiter = {
  /** The send; null for a regeneration. */
  turn: PendingSend | null;
  timer?: ReturnType<typeof setTimeout>;
  resolve: (sendable: boolean) => void;
};

type OpenedRead = {
  cached: boolean;
  waiting: Waiter[];
  /** An identified send was ready or the cap ran out and went out before the page landed. */
  overtaken: boolean;
  /** A connected send went first (`releaseConnectedSend`): the opener stops its read. */
  sentFirst: boolean;
  stopRead?: () => void;
};

/** Chats whose opening page is being read, by chat id: the newest page under the cached one on
 * screen, or a Library hit's window under an empty thread, or under this device's cached page
 * once it is read and holds the hit. */
const openReads = new Map<string, OpenedRead>();

/** The waiter stops waiting: `sendable` says whether its turn may go out. */
function settle(read: OpenedRead, waiter: Waiter, sendable: boolean): void {
  clearTimeout(waiter.timer);
  const index = read.waiting.indexOf(waiter);
  if (index >= 0) read.waiting.splice(index, 1);
  waiter.resolve(sendable);
}

/** The file layer loads expo-file-system: only a file left behind at sign-out needs it. */
function discardLocalCopy(uri: string | undefined): void {
  if (!uri) return;
  void import("@/features/attachments/model/localAttachmentFile")
    .then((file) => file.discardLocalCopy(uri))
    .catch(() => {});
}

export type OpenedPageRead = {
  /** This chat's own cached history is on screen, so a new identified send can proceed. */
  painted: () => void;
  /** The page landed or the read failed: held turns go out. False when one went first, so the page may hold it. */
  release: () => boolean;
  hasSend: () => boolean;
  /** The view moved on: held turns stay unsent and go back to this chat's composer. */
  cancel: (home: DraftHome | null) => void;
  /** The chat is gone: held turns stay unsent and go back to New Chat's composer. */
  chatGone: (home: DraftHome | null) => void;
  /** `stop` runs once a connected send goes before the page (at once if one went already). */
  whenSentFirst: (stop: () => void) => void;
};

/**
 * Hands turns that never went out back to a composer, text and file. A retried
 * send keeps its Retry on its chat unless the chat is gone. With no composer
 * (signed out) only the file's local copy is cleaned up.
 */
function giveBack(turns: PendingSend[], thread: string, home: DraftHome | null, chatGone: boolean): void {
  for (const turn of turns) {
    turn.takenBack = "page";
    if (turn.retryingRejected && !chatGone) continue;
    const draft = turn.options.composerDraft ?? { text: turn.content, attachment: null };
    if (!home) {
      discardLocalCopy(draft.attachment?.localUri);
      continue;
    }
    home.stashFailedDraftForThread(thread, draft.text);
    // Queued once the view that moved on has settled: a composer still listening for the old thread
    // (its effect cleans up after this one) must not take the file into the thread now shown.
    const file = draft.attachment;
    if (file) void Promise.resolve().then(() => queueComposerAttachment(file, thread));
  }
}

/** New Chat's composer as a deleted chat's unsent turns reach it: its thread, and its open text. */
type NewChatHome = DraftHome & {
  getThreadKey: () => string;
  inputRef: { current: string };
  setInput: (text: string) => void;
};

/**
 * A deleted chat's unsent turns (its Retry queue) go back to New Chat's composer, text and file.
 * Their texts go as one draft, a blank line between them (a slot takes one text, and the second
 * was dropped). With New Chat already open, the draft goes into the open composer, after any
 * text there: a stash to the thread on screen is skipped, and the text was lost. The composer
 * holds one file: the newest goes back, and the others' local copies are discarded, never left
 * behind.
 */
export function giveBackToNewChat(turns: PendingSend[], home: NewChatHome | null): void {
  const texts = turns
    .map((turn) => (turn.options.composerDraft?.text ?? turn.content).trim())
    .filter(Boolean);
  const files = turns.flatMap((turn) => {
    turn.takenBack = "page";
    const file = turn.options.composerDraft?.attachment;
    return file ? [file] : [];
  });
  const kept = home ? files.at(-1) : undefined;
  for (const file of files) if (file !== kept) discardLocalCopy(file.localUri);
  // Queued once the view that moved on has settled, as giveBack does.
  if (kept) void Promise.resolve().then(() => queueComposerAttachment(kept, COMPOSER_NEW_THREAD_KEY));
  if (!home || texts.length === 0) return;
  const text = texts.join("\n\n");
  if (home.getThreadKey() !== COMPOSER_NEW_THREAD_KEY) {
    home.stashFailedDraftForThread(COMPOSER_NEW_THREAD_KEY, text);
    return;
  }
  const open = home.inputRef.current.trim();
  home.setInput(open ? `${home.inputRef.current}\n\n${text}` : text);
}

/**
 * Keep the send cancellable until its connection is ready. If it leaves before the
 * page arrives, the loader reconciles the saved rows after the turn settles.
 */
export function beginOpenedPageRead(chatId: string): OpenedPageRead {
  const read: OpenedRead = { cached: false, waiting: [], overtaken: false, sentFirst: false };
  openReads.set(chatId, read);
  const end = (sendable: boolean) => {
    if (openReads.get(chatId) === read) openReads.delete(chatId);
    const ended = read.waiting.splice(0);
    for (const waiter of ended) settle(read, waiter, sendable);
    return ended.flatMap((waiter) => (waiter.turn ? [waiter.turn] : []));
  };
  return {
    painted: () => { read.cached = true; },
    hasSend: () => read.overtaken || read.waiting.some((waiter) => waiter.turn != null),
    release: () => {
      end(true);
      return !read.overtaken;
    },
    cancel: (home) => giveBack(end(false), chatId, home, false),
    chatGone: (home) => giveBack(end(false), COMPOSER_NEW_THREAD_KEY, home, true),
    whenSentFirst: (stop) => {
      if (read.sentFirst) stop();
      else read.stopRead = stop;
    },
  };
}

/**
 * What `start` reads, or null once a connected send went before it (`releaseConnectedSend`): the
 * server answers a page read only after the turn it holds, which kept the chat loading (no older
 * pages, no plans sheet) for the whole reply. The read after the turn brings the page instead
 * (review of #3163). `signal` is the view's: leaving ends the read too.
 */
export async function unlessSentFirst<T>(
  read: OpenedPageRead, signal: AbortSignal, start: (signal: AbortSignal) => Promise<T>,
): Promise<T | null> {
  const stop = new AbortController();
  const end = () => stop.abort();
  signal.addEventListener("abort", end, { once: true });
  let sent = false;
  const sentFirst = new Promise<null>((resolve) => read.whenSentFirst(() => { sent = true; end(); resolve(null); }));
  // A read stopped because a send went first ends as nothing; any other failure is the caller's.
  const reading = start(stop.signal).catch((error: unknown) => {
    if (sent) return null;
    throw error;
  });
  try {
    return await Promise.race([reading, sentFirst]);
  } finally {
    signal.removeEventListener("abort", end);
  }
}

/**
 * Whether `turn` may go out on `chatId`: at once when no page is being read for
 * the chat, else when connected on a painted page, the read ends or the cap elapses. False when the chat is
 * gone or the view moved on (the turn then comes back as a draft), or when Stop
 * withdrew it.
 */
export function whenOpenedPageSettled(chatId: string | null, turn: PendingSend | null = null): Promise<boolean> {
  const read = chatId ? openReads.get(chatId) : undefined;
  if (!read) return Promise.resolve(true);
  return new Promise((resolve) => {
    const waiter: Waiter = { turn, resolve };
    waiter.timer = setTimeout(() => {
      read.overtaken = true;
      settle(read, waiter, true);
    }, OPENED_PAGE_WAIT_MS);
    read.waiting.push(waiter);
  });
}

/**
 * Stop came before `turn` (null: a regeneration) went out: it stops waiting for
 * the page and must not go. It never counts as going first, and the page read
 * never hands it back: whoever sent it does.
 */
export function withdrawFromOpenedPage(chatId: string | null, turn: PendingSend | null): void {
  const read = chatId ? openReads.get(chatId) : undefined;
  const waiter = read?.waiting.find((candidate) => candidate.turn === turn);
  if (read && waiter) settle(read, waiter, false);
}

/** Regenerations depend on the newest answer and retries may already be in the page.
 * Only a new turn with a stable identity can safely pass the background refresh. */
export function releaseConnectedSend(chatId: string | null, turn: PendingSend | null): void {
  if (!chatId || !turn?.clientMessageId || !turn.messageId || turn.retryingRejected || turn.options.offlineId) return;
  const read = openReads.get(chatId);
  if (!read?.cached) return;
  const waiter = read.waiting.find((candidate) => candidate.turn === turn);
  if (!waiter) return;
  read.overtaken = true;
  read.sentFirst = true;
  settle(read, waiter, true);
  // The server answers a page read after the turn it holds: the opener reads it after the turn.
  read.stopRead?.();
}
