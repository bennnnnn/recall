/**
 * When this phone last changed what the account keeps in Library: an upload asked for or
 * confirmed, a file deleted or cancelled. Settings' storage line reads `/attachments/storage`
 * again on focus only once its copy is stale or older than this (`useLibraryStorage`).
 */
let changedAt = 0;

export function noteLibraryChanged(): void {
  // Strictly later than any read stamped this millisecond, so the read after it is not skipped.
  changedAt = Math.max(Date.now(), changedAt + 1);
}

export function libraryChangedAt(): number {
  return changedAt;
}
