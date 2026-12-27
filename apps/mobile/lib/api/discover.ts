import { request } from "@/lib/api/client";
import type { Usage } from "@/lib/api/types";

export const discoverApi = {
  todayUsage: (token: string) => request<Usage>("/chats/usage/today", token),
};
