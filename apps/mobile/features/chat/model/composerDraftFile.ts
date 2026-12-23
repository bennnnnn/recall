import { lastDraftSave } from "@/features/chat/model/composerDraftReset";
import { MAX_DRAFTS } from "@/features/chat/model/composerThreadDraft";
import { notePadMathDraft } from "@/features/chat/model/padMathDrafts";
import { durableFile } from "@/lib/storage/durableFile";
import { parseJsonRecord } from "@/lib/fence/json";

/**
 * The composer's unsent text for each chat (and New Chat), kept on disk for this
 * account: drafts lived only in memory and were gone when the phone closed the
 * app in the background. A durable file (`lib/storage/durableFile.ts`): in the cache directory the OS
 * deleted them when storage ran low, and an Android kill mid-write lost every draft.
 */
const draftsFile = durableFile("recall-composer-drafts.json", "recall-composer-drafts.json", joinDrafts);

/** Tagged with the account that typed them, so another account's file is never used. `math`
 * names the drafts whose maths the math keyboard wrote; a message waiting to send carries its own
 * (its only copy is here once the composer emptied; review of #3197). */
export type Outgoing = { id: string; key: string; text: string; dispatched?: boolean; math?: true };
type Stored = { outgoing?: Outgoing[]; user_id: string; drafts: Record<string, string>; math?: string[] };

/**
 * An earlier version's drafts (`former`) joined into this version's file (`current`), written
 * in a run that could not read them: the same account's, each chat's newer draft kept. Another
 * account's, or a file that is not drafts, leaves `current` as it is.
 */
function joinDrafts(current: string, former: string): string {
  const now = parseJsonRecord(current);
  const old = parseJsonRecord(former);
  if (!now || !old || now.user_id !== old.user_id) return current;
  const nowDrafts = (typeof now.drafts === "object" && now.drafts) || {};
  const oldDrafts = (typeof old.drafts === "object" && old.drafts) || {};
  const drafts = { ...oldDrafts, ...nowDrafts } as Record<string, string>;
  const fromOld = (Array.isArray(old.math) ? old.math : []).filter((key) => !(key in nowDrafts));
  const math = [...new Set([...(Array.isArray(now.math) ? now.math : []), ...fromOld])];
  const joined: Stored = { user_id: String(now.user_id), drafts, ...(Array.isArray(now.outgoing) ? { outgoing: now.outgoing } : {}), ...(math.length ? { math } : {}) };
  return JSON.stringify(joined);
}

/** This account's drafts by thread key; empty when there is none, it is unreadable or another account wrote it. */
export async function readComposerDrafts(owner: string, restore?: (item: Outgoing) => void, mark = notePadMathDraft): Promise<Map<string, string>> {
  const drafts = new Map<string, string>();
  const raw = await draftsFile.read();
  const stored = raw === null ? null : parseJsonRecord(raw);
  const saved = stored?.user_id === owner ? stored.drafts : null;
  if (typeof saved !== "object" || saved === null) return drafts;
  if (Array.isArray(stored?.outgoing)) {
    for (const item of stored.outgoing) {
      if (typeof item?.id !== "string" || typeof item.key !== "string" || typeof item.text !== "string" || !item.text.trim()) continue;
      if (item.math === true) mark(item.text);
      restore?.(item);
    }
  }
  const math = new Set(Array.isArray(stored?.math) ? stored.math : []);
  for (const [key, text] of Object.entries(saved)) {
    if (typeof text !== "string" || !text.trim()) continue;
    drafts.set(key, text);
    if (math.has(key)) mark(text);
  }
  return drafts;
}

/** Keep `drafts` (the least recently written first) for `owner`; with none left, the file goes.
 * `isMath` says which were written on the math keyboard, as the caller read it before the write:
 * a session's end forgets the marks while this module loads (review of #3197). */
export function writeComposerDrafts(
  owner: string, drafts: Map<string, string>, isMath: (text: string) => boolean,
  outgoing: Outgoing[] = [], onFailure?: () => void,
): Promise<void> {
  const kept = [...drafts].filter(([, text]) => text.trim()).slice(-MAX_DRAFTS);
  if (!kept.length && !outgoing.length) return draftsFile.clear(onFailure);
  const math = kept.filter(([, text]) => isMath(text)).map(([key]) => key);
  const sending = outgoing.map(({ math: _was, ...item }) => (isMath(item.text) ? { ...item, math: true as const } : item));
  const stored: Stored = { user_id: owner, ...(sending.length ? { outgoing: sending } : {}), drafts: Object.fromEntries(kept), ...(math.length ? { math } : {}) };
  return draftsFile.write(JSON.stringify(stored), onFailure);
}

/**
 * A chosen sign-out or a deleted account (`owner`, when known): its drafts go. Another
 * account's file stays: one the server ended kept it for that account's return, and this
 * account wrote nothing over it (review of #3197). The maths marks went with the session's reset.
 */
export async function clearSavedComposerDrafts(owner?: string): Promise<void> {
  await lastDraftSave().catch(() => undefined);
  if (owner !== undefined) {
    const raw = await draftsFile.read();
    const stored = raw === null ? null : parseJsonRecord(raw);
    if (typeof stored?.user_id === "string" && stored.user_id !== owner) return;
  }
  return draftsFile.clear();
}
