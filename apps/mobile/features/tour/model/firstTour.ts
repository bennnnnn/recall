/**
 * Whether the first tour is due: once on a phone, for an account that has never chatted
 * (`useFirstRun`), so an account that signs in again on a new phone never sees it.
 */
import { useEffect, useState } from "react";

import { useFirstRun } from "@/features/chat/model/firstRun";
import { createFilePref } from "@/lib/storage/filePrefs";

export const firstTourSeen = createFilePref<boolean>(
  "recall.first-tour-seen.txt",
  (raw) => raw === "1",
  (seen) => (seen ? "1" : "0"),
);

export function useFirstTourDue(): boolean {
  const firstRun = useFirstRun();
  const [seen, setSeen] = useState<boolean | null>(() => firstTourSeen.peek());
  useEffect(() => {
    if (seen !== null) return;
    let live = true;
    void firstTourSeen.get().then((saved) => {
      if (live) setSeen(saved);
    });
    return () => {
      live = false;
    };
  }, [seen]);
  return firstRun && seen === false;
}
