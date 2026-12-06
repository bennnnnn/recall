import { request, requestRevalidated } from "@/lib/api/client";
import { confirmedDelete } from "@/lib/api/confirmedDelete";
import { apiPath } from "@/lib/api/path";
import type { Memory } from "@/lib/api/types";
import type { MemoryDocuments } from "@/features/memory/types";

export const memoriesApi = {
  listMemories: (token: string) => request<Memory[]>("/memories", token),
  /** Read on every visit and scan poll; unchanged pages are a 304 by their ETag. */
  listMemoryDocuments: (token: string) =>
    requestRevalidated<MemoryDocuments>("/memories/documents", token),
  deleteMemoryDocument: (token: string, key: string) =>
    request<void>(apiPath`/memories/documents/${key}`, token, { method: "DELETE" }),
  /** A fact's new words: the only change the phone makes to one. */
  updateMemory: (token: string, memoryId: string, text: string) =>
    request<Memory>(apiPath`/memories/${memoryId}`, token, {
      method: "PATCH",
      body: JSON.stringify({ text }),
    }),
  deleteMemory: (token: string, memoryId: string) =>
    request<void>(apiPath`/memories/${memoryId}`, token, { method: "DELETE" }),
  /** Called only after the user confirmed it, and says so (`confirmedDelete`). */
  clearMemories: (token: string) => request<void>("/memories", token, confirmedDelete()),
};
