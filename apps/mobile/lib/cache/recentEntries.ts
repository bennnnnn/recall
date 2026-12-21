/**
 * Bounded "most recent" collections: an entry written again becomes the newest, and past
 * ``max`` the oldest go. For per-chat records a session keeps (the chats it read, the chats
 * known to hold a reply): a long session opened chats without end, and each kept its entry.
 */

/** ``map.set(key, value)`` as the newest entry; the oldest past ``max`` are dropped. */
export function setRecent<K, V>(map: Map<K, V>, key: K, value: V, max: number): void {
  map.delete(key);
  map.set(key, value);
  dropOldest(map, max);
}

/** ``set.add(key)`` as the newest entry; the oldest past ``max`` are dropped. */
export function addRecent<K>(set: Set<K>, key: K, max: number): void {
  set.delete(key);
  set.add(key);
  dropOldest(set, max);
}

function dropOldest<K>(store: Map<K, unknown> | Set<K>, max: number): void {
  for (const key of store.keys()) {
    if (store.size <= max) return;
    store.delete(key);
  }
}
