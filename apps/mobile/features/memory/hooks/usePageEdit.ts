import type { TFunction } from "i18next";
import { useCallback, useState } from "react";

import type { ActionFeedbackApi } from "@/contexts/actionFeedbackCore";
import { factDisplayText, savedFactText, stripMemoryAsOf } from "@/features/memory/model/memoryFacts";
import { type MemoryChange, memoryFailureKey, type MemoryFailure } from "@/features/memory/model/memoryFailure";
import type { MemoryDocument } from "@/features/memory/types";
import { useLatestAttempt } from "@/hooks/useLatestAttempt";
import { reportRecoverableError } from "@/lib/reportRecoverableError";

/** `began`: each field as the edit opened it, or as a write that landed left it, to tell the ones the user changed. */
type Draft = { texts: Record<string, string>; began: Record<string, string>; removed: ReadonlySet<string> };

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
 * what changed (a cleared field removes its fact). A field holds the fact in the page's words
 * ("Your name is Bini"); Save writes it in the server's ("User's name is Bini",
 * `savedFactText`), which the prompt reads. Save writes only the facts the edit began with: one that
 * arrived meanwhile was never seen, so it is never deleted. A field the user left alone is not
 * written: its fact may have been changed on the server since the edit began. A failed write keeps the page in
 * edit with what was typed; the writes that landed stay.
 */
export function usePageEdit({ document, editFact, deleteFact, isCurrentView, feedback, t, onPageGone }: Params) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saving, setSaving] = useState(false);
  const beginAttempt = useLatestAttempt();

  const start = useCallback(() => {
    if (!document) return;
    const texts: Record<string, string> = {};
    for (const fact of document.facts) texts[fact.id] = factDisplayText(fact.text);
    setDraft({ texts, began: texts, removed: new Set() });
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
    const isLatest = beginAttempt();
    setSaving(true);
    let failure: MemoryFailure | null = null;
    let left = document.facts.length;
    for (const fact of document.facts) {
      if (!(fact.id in draft.texts)) continue;
      if (!draft.removed.has(fact.id) && draft.texts[fact.id] === draft.began[fact.id]) continue;
      const text = savedFactText(draft.texts[fact.id], fact.text);
      const goes = draft.removed.has(fact.id) || !text;
      if (!goes && text === stripMemoryAsOf(fact.text)) continue;
      const done = goes ? await deleteFact(fact.id) : await editFact(fact.id, text);
      if (!done.ok && done.failure !== "gone") {
        failure = done.failure;
        break;
      }
      if (goes) left -= 1;
      // A later write may fail: the page then stays in edit, and this field may be put back.
      const landed = draft.texts[fact.id];
      setDraft((current) => (current ? { ...current, began: { ...current.began, [fact.id]: landed } } : current));
    }
    // Done before the failure is worded: its connection check takes seconds (`noAnswerKey`).
    setSaving(false);
    if (failure) {
      const failed = await memoryFailureKey(failure, "memory.save_failed");
      if (isCurrentView() && isLatest()) reportRecoverableError(feedback, t(failed));
      return;
    }
    setDraft(null);
    if (left === 0 && isCurrentView()) onPageGone();
  }, [draft, document, saving, beginAttempt, deleteFact, editFact, isCurrentView, feedback, t, onPageGone]);

  return { draft, saving, start, cancel, change, remove, save };
}
