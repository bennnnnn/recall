import { useCallback, useEffect, useRef, useState } from "react";

import { useReadFailureReport } from "@/hooks/useReadFailureReport";
import type { ChatListPaging } from "@/features/chat/model/chatListCache";
import { isExpectedReadFailure } from "@/lib/cache/sessionResource";

type Deps = {
  session: number;
  /** True while the drawer still shows the account the read started for. */
  current: () => boolean;
};

/**
 * One page read at a time for one list (the older dated chats, or the archived ones). Only the
 * latest read settles the state: one the last account started lands nowhere, and a fresh list
 * read while a page reads leaves its spinner alone.
 */
export function useDrawerPaging({ session, current }: Deps) {
  // A next page that failed is no refresh: the toast says what its row says.
  const reportFailure = useReadFailureReport("common.load_more_failed");
  const [paging, setPaging] = useState<ChatListPaging>("idle");
  const nextId = useRef(0);
  const activeId = useRef(0);

  // Another account starts with no read in flight and nothing failed.
  useEffect(() => {
    activeId.current = 0;
    setPaging("idle");
  }, [session]);

  const readPage = useCallback(async (read: () => Promise<void>) => {
    if (activeId.current || !current()) return;
    const id = ++nextId.current;
    activeId.current = id;
    setPaging("loading");
    try {
      await read();
      if (activeId.current === id && current()) setPaging("idle");
    } catch (caught) {
      // The rows shown stay; Retry reads the page again.
      const error = caught instanceof Error ? caught : new Error(String(caught));
      if (activeId.current !== id || !current()) return;
      setPaging("failed");
      if (!isExpectedReadFailure(error)) reportFailure(error);
    } finally {
      if (activeId.current === id) activeId.current = 0;
    }
  }, [current, reportFailure]);

  /** A fresh list drops a failed page's Retry; a page still reading keeps its spinner. */
  const settleAfterFreshList = useCallback(() => {
    setPaging((state) => (state === "loading" ? state : "idle"));
  }, []);

  return { paging, readPage, settleAfterFreshList };
}
