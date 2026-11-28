import { useCallback, useState } from "react";
import type { TFunction } from "i18next";

import type { ActionFeedbackApi } from "@/contexts/actionFeedbackCore";
import { factDisplayText } from "@/features/memory/model/memoryFacts";
import { type MemoryChange, memoryFailureKey, type MemoryFailure } from "@/features/memory/model/memoryFailure";
import type { MemoryDocument } from "@/features/memory/types";
import { reportRecoverableError } from "@/lib/reportRecoverableError";

type Draft = { texts: Record<string, string>; removed: ReadonlySet<string> };

type Params = {
  document: MemoryDocument | undefined;
  editFact: (id: string, text: string) => Promise<MemoryChange>;
  deleteFact: (id: string) => Promise<MemoryChange>;
  isCurrentView: () => boolean;
  feedback: ActionFeedbackApi | null;
  t: TFunction;
  /** Every fact went: the page is gone with them. */
  onPageGone: () => void;
};

/**
 * A page edited whole: each fact a field, any of them removed, then one Save that writes
 * what changed (a cleared field removes its fact). A failed write keeps the page in edit
 * with what was typed; the writes that landed stay.
 */
export function usePageEdit({ document, editFact, deleteFact, isCurrentView, feedback, t, onPageGone }: Params) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saving, setSaving] = useState(false);

  const start = useCallback(() => {
    if (!document) return;
    const texts: Record<string, string> = {};
    for (const fact of document.facts) texts[fact.id] = factDisplayText(fact.text);
    setDraft({ texts, removed: new Set() });
  }, [document]);

  const cancel = useCallback(() => {
    if (!saving) setDraft(null);
  }, [saving]);

  const change = useCallback((id: string, text: string) => {
    setDraft((current) => (current ? { ...current, texts: { ...current.texts, [id]: text } } : current));
  }, []);

  const remove = useCallback((id: string) => {
    setDraft((current) => (current ? { ...current, removed: new Set([...current.removed, id]) } : current));
  }, []);

  const save = useCallback(async () => {
    if (!draft || !document || saving) return;
    setSaving(true);
    let failure: MemoryFailure | null = null;
    let left = document.facts.length;
    for (const fact of document.facts) {
      const text = (draft.texts[fact.id] ?? "").trim();
      const goes = draft.removed.has(fact.id) || !text;
      if (!goes && text === factDisplayText(fact.text)) continue;
      const done = goes ? await deleteFact(fact.id) : await editFact(fact.id, text);
      if (!done.ok && done.failure !== "gone") {
        failure = done.failure;
        break;
      }
      if (goes) left -= 1;
    }
    setSaving(false);
    if (failure) {
      if (isCurrentView()) reportRecoverableError(feedback, t(memoryFailureKey(failure, "memory.edit_failed")));
      return;
    }
    setDraft(null);
    if (left === 0 && isCurrentView()) onPageGone();
  }, [draft, document, saving, deleteFact, editFact, isCurrentView, feedback, t, onPageGone]);

  return { draft, saving, start, cancel, change, remove, save };
}
