import React, { createContext, useContext } from "react";

import type { EmailDraft } from "@/lib/richBlocks";

/** `was`: the draft's text as the reply holds it, which tells it from the reply's other drafts. */
export type SaveEmailDraft = (messageId: string, draft: EmailDraft, was: string) => Promise<boolean>;

const EmailDraftSaveContext = createContext<SaveEmailDraft | null>(null);

export function EmailDraftPersistProvider({
  save,
  children,
}: {
  save: SaveEmailDraft;
  children: React.ReactNode;
}) {
  return (
    <EmailDraftSaveContext.Provider value={save}>{children}</EmailDraftSaveContext.Provider>
  );
}

export function useEmailDraftSave(): SaveEmailDraft | null {
  return useContext(EmailDraftSaveContext);
}
