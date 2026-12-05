import { useCallback, useEffect, useRef, useState } from "react";
import { useFocusEffect } from "expo-router";

import { useAccountSession } from "@/contexts/accountSession";
import { useAuth } from "@/contexts/AuthContext";
import { attachmentsApi, libraryChangedAt, noteLibraryChanged } from "@/features/attachments/api";
import { isContextFresh } from "@/lib/cache/freshness";
import { onAppEvent } from "@/lib/appEvents";
import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";
import { getSessionGeneration } from "@/lib/auth/session";
import { reportFailure } from "@/lib/sentry";

type LibraryStorage = { usedBytes: number; limitBytes: number };

/**
 * What the account keeps in Library against its plan's total, read when the screen shows and
 * the last read is older than the context window (20 s) or older than a change: a file
 * uploaded or deleted (`libraryChanges`), a picture saved, chats deleted, or a plan bought
 * (another key), so each shows on the way back; and once when the API answers after an outage.
 * Coming back from each Settings sub-page within the window reads nothing. Keyed on the
 * account, never the token: the hourly token rotation reads nothing again (NET-11). Another
 * account's or plan's numbers are never shown.
 */
export function useLibraryStorage(): LibraryStorage | null {
  const { account, getToken } = useAccountSession();
  const { user } = useAuth();
  const key = `${getSessionGeneration()}:${account ?? ""}:${user?.plan ?? ""}`;
  const [read, setRead] = useState<{ key: string; storage: LibraryStorage } | null>(null);
  const readAtRef = useRef<number | undefined>(undefined);
  // The account and plan the last read was for.
  const readKeyRef = useRef<string | null>(null);
  // The account and plan now: a read made under another lands nowhere.
  const keyRef = useRef(key);
  useEffect(() => {
    keyRef.current = key;
  }, [key]);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // A picture saved into a chat, or chats deleted with their files, changes the total too.
  useEffect(() => {
    const stops = [onAppEvent("attachmentAdded", noteLibraryChanged), onAppEvent("chatsDeleted", noteLibraryChanged)];
    return () => stops.forEach((stop) => stop());
  }, []);

  const load = useCallback(() => {
    const token = getToken();
    if (!account || !token) return;
    // Stamped as it is sent: a change made while it is out is newer than it.
    const sentAt = Date.now();
    attachmentsApi
      .getLibraryStorage(token)
      .then((r) => {
        // An answer for another account or plan (it changed while this read was out) is not
        // this screen's: it neither shows nor counts as the read since an outage.
        if (!mountedRef.current || keyRef.current !== key) return;
        readAtRef.current = sentAt;
        readKeyRef.current = key;
        setRead({ key, storage: { usedBytes: r.used_bytes, limitBytes: r.limit_bytes } });
      })
      .catch((error: unknown) => reportFailure("library_storage", error));
  }, [account, getToken, key]);

  const readOnFocus = useCallback(() => {
    const readAt = readAtRef.current;
    const current = readKeyRef.current === key && readAt != null && readAt > libraryChangedAt();
    if (current && isContextFresh(readAt)) return;
    load();
  }, [key, load]);

  useFocusEffect(readOnFocus);
  useReconnectRefresh(load, { readAt: () => readAtRef.current });

  return read?.key === key ? read.storage : null;
}
