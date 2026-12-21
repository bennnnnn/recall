/**
 * Which inline WebView blocks (a chart, a Mermaid diagram, a molecule's 2D drawing) may
 * keep a WebView mounted. `webViewMountQueue` only staggers their loading; once loaded, a
 * block kept its WebView for as long as its row stayed mounted, so a reply drawing five
 * molecules held five. A block near the screen always holds one; of the blocks that left
 * it, only the most recently near keep theirs, up to `MAX_RESIDENT_INLINE_WEBVIEWS` in all,
 * so a short scroll back finds them still drawn. The rest show their loading placeholder,
 * at the same height, and load again when they come back.
 *
 * Framework-free, as the mount queue is: `components/rich/useInlineWebView.ts` is the
 * React side. Work is linear in the blocks mounted at once (a handful).
 */
import { createListenerSet } from "@/lib/listenerSet";

export const MAX_RESIDENT_INLINE_WEBVIEWS = 3;

type Entry = { near: boolean; lastNear: number; resident: boolean };

const entries = new Map<string, Entry>();
const changes = createListenerSet();
let clock = 0;

/** Near blocks, then the most recently near of the rest while the cap allows. */
function settle(): void {
  let near = 0;
  const away: [string, Entry][] = [];
  for (const pair of entries) {
    if (pair[1].near) near += 1;
    else if (pair[1].resident) away.push(pair);
  }
  away.sort((a, b) => b[1].lastNear - a[1].lastNear);
  const kept = new Set(away.slice(0, Math.max(0, MAX_RESIDENT_INLINE_WEBVIEWS - near)).map(([id]) => id));
  let changed = false;
  for (const [id, entry] of entries) {
    const resident = entry.near || kept.has(id);
    if (resident !== entry.resident) {
      entry.resident = resident;
      changed = true;
    }
  }
  if (changed) changes.emit();
}

/** Where a block is: near the screen or not. Registers it on first call. */
export function setInlineWebViewNear(id: string, near: boolean): void {
  const entry = entries.get(id) ?? { near: false, lastNear: 0, resident: false };
  if (entries.get(id) === entry && entry.near === near) return;
  // The last moment it was near: leaving the screen ranks it among the kept.
  if (near || entry.near) entry.lastNear = ++clock;
  entry.near = near;
  entries.set(id, entry);
  settle();
}

export function forgetInlineWebView(id: string): void {
  if (entries.delete(id)) settle();
}

/**
 * The phone is short of memory: every block away from the screen lets its WebView go now
 * (each holds a page of its own). Near blocks keep theirs; one let go loads again when it
 * comes back, as one past the cap does.
 */
export function releaseAwayInlineWebViews(): void {
  let changed = false;
  for (const entry of entries.values()) {
    if (entry.near || !entry.resident) continue;
    entry.resident = false;
    changed = true;
  }
  if (changed) changes.emit();
}

export function isInlineWebViewResident(id: string): boolean {
  return entries.get(id)?.resident ?? false;
}

export const subscribeInlineWebViews = changes.subscribe;

/** Test-only: reset all state between test cases. */
export function resetInlineWebViewsForTest(): void {
  entries.clear();
  changes.clear();
  clock = 0;
}
