import { useCallback } from "react";
import { useRouter } from "expo-router";

import { prefetchGallery } from "@/features/attachments/model/galleryListCache";
import { closeDrawer, openPlansGlobal, startNewChatGlobal } from "@/features/chat/drawer/drawer";

/** Where the drawer's fixed buttons go: each closes the drawer first. */
export function useDrawerNavigation(token: string | null) {
  const router = useRouter();

  const newChat = useCallback(() => {
    closeDrawer();
    startNewChatGlobal();
  }, []);

  const openSettings = useCallback(() => {
    closeDrawer();
    router.push("/settings");
  }, [router]);

  // The plans page is the chat screen's: the drawer closes and the page opens over the chat.
  const openPlans = useCallback(() => {
    closeDrawer();
    openPlansGlobal();
  }, []);

  const openReminders = useCallback(() => {
    closeDrawer();
    router.push("/todos");
  }, [router]);

  const openGallery = useCallback(() => {
    if (token) prefetchGallery(token);
    closeDrawer();
    router.push("/gallery");
  }, [router, token]);

  return { newChat, openSettings, openPlans, openReminders, openGallery };
}
