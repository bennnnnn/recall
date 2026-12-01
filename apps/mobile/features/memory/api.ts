import { request, requestRevalidated } from "@/lib/api/client";
import { confirmedDelete } from "@/lib/api/confirmedDelete";
import { apiPath } from "@/lib/api/path";
import type { Memory } from "@/lib/api/types";
import type { MemoryDocuments } from "@/features/memory/types";

type MemoryPatch = {
  text?: string;
  status?: "active" | "muted" | "superseded";
};

export const memoriesApi = {
  listMemories: (token: string) => request<Memory[]>("/memories", token),
  /** Read on every visit and scan poll; unchanged pages are a 304 by their ETag. */
  listMemoryDocuments: (token: string) =>
    requestRevalidated<MemoryDocuments>("/memories/documents", token),
  deleteMemoryDocument: (token: string, key: string) =>
    request<void>(apiPath`/memories/documents/${key}`, token, { method: "DELETE" }),
  updateMemory: (token: string, memoryId: string, patch: string | MemoryPatch) =>
    request<Memory>(apiPath`/memories/${memoryId}`, token, {
      method: "PATCH",
      body: JSON.stringify(typeof patch === "string" ? { text: patch } : patch),
    }),
  deleteMemory: (token: string, memoryId: string) =>
    request<void>(apiPath`/memories/${memoryId}`, token, { method: "DELETE" }),
  /** Called only after the user confirmed it, and says so (`confirmedDelete`). */
  clearMemories: (token: string) => request<void>("/memories", token, confirmedDelete()),
};
