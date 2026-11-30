import type { Memory } from "@/lib/api/types";

export type { Memory } from "@/lib/api/types";

/** The server files every fact under a fixed topic: no page per subject (2026-11-28). */
export type MemoryDocumentGroup = "you" | "topics";

/** Every fact with the same topic, read as one page (Claude-style memory). */
export type MemoryDocument = {
  key: string;
  group: MemoryDocumentGroup;
  /** English (the app shows its own words for each standard topic). */
  title: string;
  summary: string;
  updated_at: string | null;
  facts: Memory[];
};

export type MemoryDocuments = {
  documents: MemoryDocument[];
  /** True while Recall reads the user's recent chats for the first time. */
  scanning: boolean;
};

export type MemoryInstructResult = {
  reply: string;
  applied: number;
  /** Edits the model proposed that never landed. */
  dropped?: number;
  documents: MemoryDocument[];
};
