import { isServerId } from "@/lib/serverId";
import type { Message } from "@/lib/api";
import { isJsonRecord } from "@/lib/fence/json";
import { parseUserMessageContent } from "@/lib/messageAttachments";
import { keepsPendingPhoto } from "@/features/chat/model/latePhoto";

type OrphanFile = {
  uri: string;
  name: string | null | undefined;
  contentType: string | null | undefined;
};

/** Previews of the files this phone sent; the server's rows never carry them. */
const LOCAL_FILE_FIELDS = [
  "local_image_uri",
  "local_file_uri",
  "local_file_name",
  "local_file_content_type",
] as const;

/** JSON-like equality; null, undefined and a missing field read the same. */
function sameValue(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (a == null || b == null) return a == null && b == null;
  if (Array.isArray(a) && Array.isArray(b)) {
    return a.length === b.length && a.every((item, index) => sameValue(item, b[index]));
  }
  return isJsonRecord(a) && isJsonRecord(b) && sameFields(a, b);
}

function sameFields(a: Record<string, unknown>, b: Record<string, unknown>, skip?: string): boolean {
  for (const key of new Set([...Object.keys(a), ...Object.keys(b)])) {
    if (key !== skip && !sameValue(a[key], b[key])) return false;
  }
  return true;
}

/** True when `next` draws exactly like `prior`. `renderKey` is the list key, not anything drawn. */
export function drawsSame(prior: Message, next: Message): boolean {
  return prior === next || sameFields(prior, next, "renderKey");
}

/**
 * The server's row with what only this phone holds for it: its file previews, its list key,
 * and the wait for a photo still on its way to it (a read before the photo landed keeps it).
 */
function withLocalFields(row: Message, prior: Message, now: number): Message {
  const carried: Partial<Message> = {};
  for (const field of LOCAL_FILE_FIELDS) {
    if (row[field] == null && prior[field] != null) carried[field] = prior[field];
  }
  if (row.renderKey == null && prior.renderKey != null) carried.renderKey = prior.renderKey;
  if (keepsPendingPhoto(prior, row, now)) carried.photo_pending_until = prior.photo_pending_until;
  return Object.keys(carried).length > 0 ? { ...row, ...carried } : row;
}

/**
 * A row the view already shows under the same id keeps its object when the
 * server's copy draws the same, so its memoized bubble does not render (and
 * parse its markdown) again.
 */
function settleRow(prior: Message | undefined, row: Message, now = Date.now()): Message {
  if (!prior) return row;
  const next = withLocalFields(row, prior, now);
  return drawsSame(prior, next) ? prior : next;
}

/** `previous` itself when every row kept its object: React then skips the update. */
function unlessUnchanged(previous: Message[], next: Message[]): Message[] {
  const same = next.length === previous.length && next.every((row, index) => row === previous[index]);
  return same ? previous : next;
}

/** Local previews of optimistic rows the server copy replaces under a new id. A row with a saved
 * id is another message, off this page: its photo went to the page's first one. */
function orphanLocalFiles(previous: Message[], incomingIds: ReadonlySet<string>) {
  const images: string[] = [];
  const files: OrphanFile[] = [];
  for (const m of previous) {
    if (incomingIds.has(m.id) || m.role !== "user" || isServerId(m.id)) continue;
    if (m.local_image_uri) images.push(m.local_image_uri);
    if (m.local_file_uri) {
      files.push({ uri: m.local_file_uri, name: m.local_file_name, contentType: m.local_file_content_type });
    }
  }
  return { images, files };
}

function adoptOrphanFiles(msg: Message, orphans: ReturnType<typeof orphanLocalFiles>): Message {
  if (msg.role !== "user" || (msg.local_image_uri && msg.local_file_uri)) return msg;
  const parsed = parseUserMessageContent(msg.content);
  let local_image_uri = msg.local_image_uri ?? null;
  let local_file_uri = msg.local_file_uri ?? null;
  let local_file_name = msg.local_file_name ?? null;
  let local_file_content_type = msg.local_file_content_type ?? null;
  if (!local_image_uri && parsed.images.length > 0 && orphans.images.length > 0) {
    local_image_uri = orphans.images.shift() ?? null;
  }
  if (!local_file_uri && (parsed.files.length > 0 || parsed.hasFileAttachment) && orphans.files.length > 0) {
    const file = orphans.files.shift();
    if (file) {
      local_file_uri = file.uri;
      local_file_name = local_file_name ?? file.name ?? null;
      local_file_content_type = local_file_content_type ?? file.contentType ?? null;
    }
  }
  if (local_image_uri === (msg.local_image_uri ?? null) && local_file_uri === (msg.local_file_uri ?? null)) {
    return msg;
  }
  return { ...msg, local_image_uri, local_file_uri, local_file_name, local_file_content_type };
}

/**
 * When a silent refetch replaces the message list, keep local preview URIs
 * from optimistic bubbles so sent images don't flash blur/spinner while the
 * remote attachment file loads.
 *
 * Optimistic sends use `local-*` ids; the server list uses UUIDs, so matching
 * by id alone is not enough — also transfer orphaned local URIs onto incoming
 * user messages that carry the same attachment markers, in order. Only a row
 * the view does not show yet can be that copy: one it shows already keeps its
 * own picture.
 */
export function mergeLocalAttachmentUris(
  previous: Message[],
  incoming: Message[],
): Message[] {
  if (previous.length === 0) return incoming;
  const byId = new Map(previous.map((m) => [m.id, m]));
  const byClient = new Map(previous.filter((row) => row.client_message_id)
    .map((row) => [`${row.role}:${row.client_message_id}`, row]));
  const incomingIds = new Set(incoming.map((m) => m.id));
  for (const row of incoming) {
    if (!row.client_message_id || byId.has(row.id)) continue;
    const prior = byClient.get(`${row.role}:${row.client_message_id}`);
    if (!prior) continue;
    byId.set(row.id, { ...prior, renderKey: prior.renderKey ?? prior.id });
    incomingIds.add(prior.id);
  }
  const orphans = orphanLocalFiles(previous, incomingIds);
  const merged = incoming.map((msg) => {
    const prior = byId.get(msg.id);
    return prior ? settleRow(prior, msg) : adoptOrphanFiles(msg, orphans);
  });

  // A prior turn's assistant is not proof that the current reply was saved.
  // Keep only the current turn's partial until an assistant follows the latest
  // persisted user; otherwise refetching a second turn silently drops its reply.
  const latestIncomingUser = incoming.findLastIndex((m) => m.role === "user");
  const hasCurrentAssistant = incoming
    .slice(latestIncomingUser + 1)
    .some((m) => m.role === "assistant");
  if (!hasCurrentAssistant) {
    const latestPreviousUser = previous.findLastIndex((m) => m.role === "user");
    const streamed = previous.slice(latestPreviousUser + 1).filter(
      (m) => m.role === "assistant" && m.id.startsWith("streamed-") && !incomingIds.has(m.id),
    );
    merged.push(...streamed);
  }

  return unlessUnchanged(previous, merged);
}

/** Whether a page holds a row of the thread: by its id, its client id, or the id its save used. */
function heldBy(page: Message[]): (row: Message) => boolean {
  const byId = new Set(page.map((row) => row.id));
  const byClient = new Set(page.filter((row) => row.client_message_id)
    .map((row) => `${row.role}:${row.client_message_id}`));
  return (row) => byId.has(row.id) ||
    Boolean(row.client_message_id && byClient.has(`${row.role}:${row.client_message_id}`)) ||
    Boolean(row.pendingSaveId && byId.has(row.pendingSaveId));
}

/** `rows`' replies the server may hold no copy of, put back into `result` under their questions. */
function keepUnsavedReplies(result: Message[], rows: Message[], held: (row: Message) => boolean): Message[] {
  let question: Message | null = null; // the line each reply stood under: a failed save names none
  for (const row of rows) {
    if (row.role === "user") question = row;
    if (!(row.pendingSaveId || row.saveUnconfirmed || row.replyNotSaved) || held(row) || result.some((item) => item.id === row.id)) continue;
    const client = row.client_message_id ?? question?.client_message_id;
    const parent = result.findIndex((item) => item.role === "user" &&
      (client ? item.client_message_id === client : item.id === question?.id));
    if (parent >= 0) result.splice(parent + 1, 0, row);
    else result.push(row);
  }
  return result;
}

/** A refreshed tail replaces only its own window. Preserve older loaded pages, and
 * keep unconfirmed replies until their own saved copy arrives, even across a later send. */
export function refreshThread(previous: Message[], page: Message[], hasOlder: boolean): Message[] {
  const included = heldBy(page);
  const first = previous.findIndex(included);
  const start = hasOlder && first > 0 ? first : 0;
  const older = previous.slice(0, start);
  const tail = previous.slice(start);
  const merged = mergeLocalAttachmentUris(tail, page);
  return unlessUnchanged(previous, keepUnsavedReplies([...older, ...merged], tail, included));
}

/** The newest page in place of an older window. The turns taken under that window's last row
 * (`windowEnd`, or the last one saved) follow it when the page was read before the server had
 * them: a line just sent, a reply being written, or one that ended while the page was read. */
export function showNewestPage(previous: Message[], page: Message[], windowEnd: string | null = null): Message[] {
  const has = heldBy(page);
  const end = previous.findIndex((row) => row.id === windowEnd);
  const since = previous.slice((end >= 0 ? end : previous.findLastIndex((row) => isServerId(row.id))) + 1);
  const start = previous.length - since.length;
  // The page's own rows: a partial reply kept with them stands among `since`, in its place. So does
  // a photo just sent, which gives its preview to no row of the page.
  const shared = [...previous.slice(0, start), ...since.filter(has)];
  const merged = mergeLocalAttachmentUris(shared, page).slice(0, page.length);
  const lastHeld = since.findLastIndex(has);
  // The question can be the last saved row itself, with only its local reply since.
  const held = previous[start + lastHeld];
  // The page has a reply to the line held last: the one written here is that reply. A reply under a
  // line asked on another device since is not.
  const asked = held?.role === "user" ? page.findIndex((row) => heldBy([row])(held)) : -1;
  const answered = asked >= 0 && page[asked + 1]?.role === "assistant";
  const later = since.slice(lastHeld + 1);
  const next = later.findIndex((row) => row.role === "user"); // from here on, a later line's
  const own = next < 0 ? later : later.slice(0, next);
  const rest = answered ? later.slice(own.length) : later;
  const known = keepUnsavedReplies(merged, [...since.slice(0, lastHeld + 1), ...(answered ? [] : own)], has);
  return [...known, ...rest.filter((row) => !known.includes(row))];
}

/** A cached page in place of the shown thread; a repaint of the same thread keeps its local previews. */
export function paintCachedThread(previous: Message[], cached: Message[]): Message[] {
  const cachedIds = new Set(cached.map((m) => m.id));
  // Carrying local previews over only makes sense within one thread; on a chat
  // swap it could put the old chat's local image on the new chat's row.
  return previous.some((m) => cachedIds.has(m.id)) ? mergeLocalAttachmentUris(previous, cached) : cached;
}

/**
 * The chat's newest page over the thread painted from cache while it loaded.
 * `painted` is what that paint showed. Rows the view added after the last row
 * it shares with the page (a sent message, its typing dots) stay after the
 * page; a turn sent on the painted page waits for the page before it goes out
 * (openedPage.ts), so the page never holds it. Rows the view took away (a reply
 * being regenerated) stay out, and a row the page left as it was keeps its object.
 */
export function mergeOpenedPage(previous: Message[], page: Message[], painted: ReadonlySet<string>): Message[] {
  const shown = new Map(previous.map((m) => [m.id, m]));
  const pageIds = new Set(page.map((m) => m.id));
  const kept = page.filter((m) => shown.has(m.id) || !painted.has(m.id));
  const lastShared = previous.findLastIndex((m) => pageIds.has(m.id));
  const added = previous.slice(lastShared + 1).filter((m) => !painted.has(m.id));
  return unlessUnchanged(previous, [...kept.map((row) => settleRow(shown.get(row.id), row)), ...added]);
}

/**
 * True when the view shows a row that neither the cached paint nor the page
 * holds: what a turn sent while the page loaded still has on screen. With none
 * left (the turn ended unsaved) a page that turn went out before is safe to merge.
 */
export function addedSincePaint(previous: Message[], page: Message[], painted: ReadonlySet<string>): boolean {
  const pageIds = new Set(page.map((m) => m.id));
  return previous.some((m) => !painted.has(m.id) && !pageIds.has(m.id));
}
