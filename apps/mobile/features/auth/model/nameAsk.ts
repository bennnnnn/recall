/**
 * Whether to ask for a name: once for an account made with an email, which comes with none. Apple
 * and Google give theirs, and someone who hid it from Apple is not asked again (owner, 2026-12-29).
 */
import { useEffect, useState } from "react";

import { useAuthOptional } from "@/contexts/AuthContext";
import { createFilePref } from "@/lib/storage/filePrefs";

/** The accounts asked on this phone, answered or skipped. */
const asked = createFilePref<readonly string[]>(
  "recall.name-asked.txt",
  (raw) => (raw ? raw.split(",") : []),
  (ids) => ids.join(","),
);

export async function markNameAsked(id: string): Promise<void> {
  const ids = await asked.get();
  if (!ids.includes(id)) await asked.set([...ids, id]);
}

/** The account to ask, or null; null until what was asked has been read. */
export function useNameDue(): string | null {
  const user = useAuthOptional()?.user ?? null;
  const nameless = user?.sign_in_provider === "email" && !user.name?.trim() ? user.id : null;
  const [due, setDue] = useState<string | null>(null);
  useEffect(() => {
    if (!nameless) return;
    let live = true;
    void asked.get().then((ids) => {
      if (live) setDue(ids.includes(nameless) ? null : nameless);
    });
    return () => {
      live = false;
    };
  }, [nameless]);
  return due === nameless ? nameless : null;
}

/** For tests: a fresh install. */
export const resetNameAskedForTest = () => asked.set([]);
