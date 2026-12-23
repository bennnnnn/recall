import { useCallback, useEffect, useRef, useState, type RefObject } from "react";

import { useAccountSession } from "@/contexts/accountSession";
import { onAppStateChange } from "@/lib/foregroundRefresh";
import { useLatestRef } from "@/lib/latestRef";
import { tokenSubject } from "@/lib/auth/tokenSubject";
import type { Outgoing } from "@/features/chat/model/composerDraftFile";
import { subscribeComposerDraftReset } from "@/features/chat/model/composerDraftReset";
import { isPadMathDraft, notePadMathDraft } from "@/features/chat/model/padMathDrafts";
import { joinWaitingWords, trimDrafts } from "@/features/chat/model/composerThreadDraft";

/** The file layer loads expo-file-system: only a read or a write needs it. */
const draftFile = () => import("@/features/chat/model/composerDraftFile");

/** Typing writes the file this long after the last key. */
const SAVE_AFTER_MS = 800;

// The composer can unmount between sign-ins. The single drafts file outlives it.
let lastSave: Promise<void> = Promise.resolve();

type Options = {
  /** Every other thread's draft; the open thread's is the field's text. */
  draftsRef: RefObject<Map<string, string>>;
  threadKeyRef: RefObject<string>;
  inputRef: RefObject<string>;
  /** Puts a saved draft in the open thread's empty field. */
  restoreOpenDraft: (text: string) => void;
};

/** Waiting words joined to a draft; maths the math keyboard wrote in either keeps the joined text
 * drawn as maths, which is marked by its exact text (review of #3197). */
function joinMarked(draft: string, words: string, math?: Set<string>): string {
  const joined = joinWaitingWords(draft, words);
  if (math) {
    if (math.has(draft) || math.has(words)) math.add(joined);
  } else if (isPadMathDraft(draft) || isPadMathDraft(words)) notePadMathDraft(joined);
  return joined;
}

function restoreWaiting(drafts: Map<string, string>, queued: Outgoing[], openKey: string, open: string, math?: Set<string>) {
  // A restart never dispatches unseen work. Apply queued words *after* the
  // newer typing wins over stale drafts, including when the user changed chats.
  for (const item of queued) {
    if (item.dispatched) continue;
    if (item.key === openKey) open = joinMarked(open, item.text, math);
    else {
      const combined = joinMarked(drafts.get(item.key) ?? "", item.text, math);
      drafts.delete(item.key);
      drafts.set(item.key, combined);
    }
  }
  trimDrafts(drafts);
  return open;
}

function mergeDrafts(
  current: Map<string, string>, saved: Map<string, string>, edited: Set<string>,
  openKey: string, input: string, queued: Outgoing[], math?: Set<string>,
): string {
  // Typing, emptying or sending during startup wins over a saved draft.
  const drafts = new Map([...saved].filter(([key]) => key !== openKey && !edited.has(key)));
  current.forEach((text, key) => {
    if (!text && drafts.has(key)) return;
    drafts.delete(key);
    drafts.set(key, text);
  });
  const typed = input || (edited.has(openKey) ? "" : saved.get(openKey) ?? "");
  const open = restoreWaiting(drafts, queued, openKey, typed, math);
  current.clear();
  drafts.forEach((text, key) => current.set(key, text));
  return open;
}

/** Whose drafts the file holds now (and for which sign-in), and whether this run has read them yet. */
type FileState = {
  owner: string | null;
  account: string | null;
  loaded: boolean;
  /**
   * The file holds this account's drafts: its load found some, or this run wrote some. Until
   * then an empty save writes nothing: it would only delete what another account's ended session
   * kept there (review of #3197).
   */
  holds?: boolean;
  dirty?: boolean;
  pending?: Promise<void>;
  timer: ReturnType<typeof setTimeout> | null;
};

/** Any draft holds text. */
function hasDraftText(drafts: ReadonlyMap<string, string>): boolean {
  for (const text of drafts.values()) if (text.trim()) return true;
  return false;
}

async function saveSnapshot(
  state: FileState, owner: string, accountRef: RefObject<string | null>,
  current: Map<string, string>, key: string, text: string, queued: Outgoing[], marks?: Set<string>,
) {
  const account = state.account;
  const drafts = new Map(current);
  drafts.delete(key);
  if (text.trim()) drafts.set(key, text);
  const empty = !hasDraftText(drafts) && !queued.length;
  if (empty && !state.holds) return;
  if (!empty) state.holds = true;
  // Which are maths, read now, the messages waiting to send included: a session's end forgets the
  // marks while the file module loads.
  const math = marks ?? new Set([...drafts.values(), ...queued.map((item) => item.text)].filter(isPadMathDraft));
  const stored = await draftFile();
  if (account !== accountRef.current) return;
  await stored.writeComposerDrafts(owner, drafts, (written) => math.has(written), queued, () => {
    // A failed write or deletion must be retried even without another edit.
    if (account === state.account) state.dirty = true;
  });
}

/**
 * The session ended: the file is let go before the composer empties, so neither the emptied
 * field nor leaving the screen writes over drafts kept for the same account's return (a session
 * the server ended, review of #3197). Kept, what was typed since the last save is written first,
 * from the drafts as they are: the hook's reset listener is subscribed before the composer's own
 * (`ComposerDraftContext`), which empties them. The next sign-in reads the file afresh; one file,
 * so another account that types before the same one returns writes its own drafts over them.
 */
function letGoOfFile(
  state: FileState, keep: boolean, current: Map<string, string>, key: string, text: string, queued: Outgoing[],
  edited: ReadonlySet<string>,
) {
  if (state.timer) clearTimeout(state.timer);
  // Detached: the next session's state is not this one's.
  const ended: FileState = { ...state };
  if (keep && state.owner && state.loaded && state.dirty) {
    lastSave = saveSnapshot(ended, state.owner, { current: state.account }, new Map(current), key, text, queued);
  } else if (keep && state.owner && !state.loaded && (edited.size > 0 || queued.length > 0)) {
    lastSave = saveBeforeLoad(ended, state.owner, new Map(current), key, text, queued, new Set(edited));
  }
  Object.assign(state, { owner: null, timer: null, dirty: false });
}

/**
 * Ended before its file was read (a cached launch the server refused while the user typed): the
 * file is read and joined to the typing as a load would, then written, so the same account's
 * return gets both (review of #3197).
 */
async function saveBeforeLoad(
  ended: FileState, owner: string, current: Map<string, string>, key: string, text: string,
  queued: Outgoing[], edited: Set<string>,
) {
  // Capture these before the reset clears the old session's math keyboard marks.
  const math = new Set([text, ...current.values(), ...queued.map((item) => item.text)].filter(isPadMathDraft));
  const stored = await lastSave.then(draftFile, draftFile);
  const fromFile: Outgoing[] = [];
  const saved = await stored.readComposerDrafts(owner, (item) => fromFile.push(item), (value) => { math.add(value); });
  const open = mergeDrafts(current, saved, edited, key, text, fromFile, math);
  const ids = new Set(queued.map((item) => item.id));
  const sending = [...fromFile.filter((item) => item.dispatched && !ids.has(item.id)), ...queued];
  ended.holds = saved.size > 0 || fromFile.length > 0;
  await saveSnapshot(ended, owner, { current: ended.account }, current, key, open, sending, math);
}

/**
 * Keeps the composer's drafts (each chat's, and New Chat's) on disk for the signed-in
 * account, and puts them back on the next run. Nothing is written before this account's
 * file is read, so a run that has not read it never writes over the drafts it holds.
 * Returns `saveSoon`: after typing settles, or at once when `now` (an emptied field is a
 * sent draft, which must not come back if the app is closed next); and `noteEdited`, for
 * each thread this run writes: its text is newer than the file's, even emptied; and `loaded`,
 * once this account's file has been read (what is handed to a composer waits for it).
 */
export function useSavedComposerDrafts({ draftsRef, threadKeyRef, inputRef, restoreOpenDraft }: Options) {
  const { account, getToken } = useAccountSession();
  const accountRef = useLatestRef(account);
  const file = useRef<FileState>({ owner: null, account: null, loaded: false, timer: null });
  const edited = useRef(new Set<string>());
  const noteEdited = useCallback((key: string) => { if (!file.current.loaded) edited.current.add(key); }, []);
  const [loaded, setLoaded] = useState(false);
  const outgoing = useRef(new Map<string, Outgoing>());
  const [restored, setRestored] = useState<Outgoing[]>([]);
  const persist = useCallback(() => {
    const state = file.current;
    if (state.timer) clearTimeout(state.timer);
    state.timer = null;
    // The session ended since: its file was let go (deleted on a chosen sign-out, kept for the
    // account's return when the server ended it), and is not written from here.
    if (!state.owner || !state.loaded || state.account !== accountRef.current) return;
    if (!state.dirty) return state.pending;
    state.dirty = false;
    state.pending = saveSnapshot(state, state.owner, accountRef, draftsRef.current,
      threadKeyRef.current, inputRef.current, [...outgoing.current.values()]);
    return state.pending;
  }, [draftsRef, threadKeyRef, inputRef, accountRef]);

  const saveNow = useCallback(() => { void persist(); }, [persist]);
  const saveSoon = useCallback((now = false) => {
    const state = file.current;
    if (state.timer) clearTimeout(state.timer);
    state.dirty = true;
    state.timer = now ? null : setTimeout(saveNow, SAVE_AFTER_MS);
    if (now) saveNow();
  }, [saveNow]);

  const remember = useCallback((item: Outgoing) => {
    outgoing.current.set(item.id, item);
    file.current.dirty = true;
    return persist();
  }, [persist]);

  // A failed send put back in the composer must be written with the new field value.
  const [returned, setReturned] = useState(0);
  useEffect(() => { if (returned) saveNow(); }, [returned, saveNow]);
  const release = useCallback((id: string, returnedToDraft = false) => {
    if (!outgoing.current.delete(id)) return;
    file.current.dirty = true;
    setRestored((items) => items.some((item) => item.id === id) ? items.filter((item) => item.id !== id) : items);
    if (returnedToDraft) setReturned((n) => n + 1);
    else saveNow();
  }, [saveNow]);

  useEffect(() => {
    const token = account ? getToken() : null;
    const owner = token ? tokenSubject(token) : null;
    const state = file.current;
    Object.assign(state, { owner, account, loaded: false, holds: false, dirty: true, pending: undefined });
    edited.current.clear();
    outgoing.current.clear();
    setRestored([]);
    setLoaded(false);
    if (!owner) return;
    let cancelled = false;
    const queued: Outgoing[] = [];
    // After the last session's last save: the same account's return reads what it wrote.
    void lastSave.then(draftFile, draftFile)
      .then((stored) => stored.readComposerDrafts(owner, (item) => queued.push(item))).then((saved) => {
      if (cancelled) return;
      const dispatched = queued.filter((item) => item.dispatched);
      for (const item of dispatched) outgoing.current.set(item.id, item);
      setRestored(dispatched);
      const openKey = threadKeyRef.current;
      const open = mergeDrafts(draftsRef.current, saved, edited.current, openKey, inputRef.current, queued);
      if (open !== inputRef.current) {
        inputRef.current = open;
        restoreOpenDraft(open);
      }
      edited.current.clear();
      state.loaded = true;
      state.holds = saved.size > 0 || queued.length > 0;
      setLoaded(true);
      if (outgoing.current.size > dispatched.length) saveNow();
    });
    return () => { cancelled = true; };
  }, [account, getToken, draftsRef, threadKeyRef, inputRef, restoreOpenDraft, saveNow]);

  useEffect(() => subscribeComposerDraftReset(({ keep }) => {
    letGoOfFile(file.current, keep, draftsRef.current, threadKeyRef.current, inputRef.current, [...outgoing.current.values()], edited.current);
  }), [draftsRef, threadKeyRef, inputRef]);

  // The phone may close the app at any time once it leaves the screen: what was typed goes now.
  useEffect(() => onAppStateChange((state) => {
    if (state !== "active") saveNow();
  }), [saveNow]);
  // So does leaving the chat screen.
  useEffect(() => saveNow, [saveNow]);

  return { saveSoon, noteEdited, loaded, remember, release, restored };
}
