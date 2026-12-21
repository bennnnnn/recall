import React, { createContext, useContext } from "react";

import type { EmailDraft } from "@/lib/richBlocks";

type SaveEmailDraft = (messageId: string, draft: EmailDraft) => Promise<boolean>;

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
