import { useCallback } from "react";
import { useRouter } from "expo-router";

import { useNavigationActions } from "@/contexts/NavigationActions";
import { prefetchGallery } from "@/features/attachments/model/galleryListCache";
import { emitAppEvent } from "@/lib/appEvents";
import { closeDrawer, openPlansGlobal, startNewChatGlobal } from "@/features/chat/drawer/drawer";

/** Where the drawer's fixed buttons go: each closes the drawer first. */
export function useDrawerNavigation(token: string | null) {
  const router = useRouter();
  const navigation = useNavigationActions();
  const visit = useCallback((href: "/settings" | "/todos" | "/gallery") => {
    navigation.run(() => {
      if (href === "/gallery" && token) prefetchGallery(token);
      closeDrawer();
      router.push(href);
    });
  }, [navigation, router, token]);

  const newChat = useCallback(() => {
    closeDrawer();
    startNewChatGlobal();
    emitAppEvent("newChatTapped", {});
  }, []);

  const openSettings = useCallback(() => visit("/settings"), [visit]);

  // The plans page is the chat screen's: the drawer closes and the page opens over the chat.
  const openPlans = useCallback(() => {
    closeDrawer();
    openPlansGlobal();
  }, []);

  const openReminders = useCallback(() => visit("/todos"), [visit]);

  const openGallery = useCallback(() => visit("/gallery"), [visit]);

  return { newChat, openSettings, openPlans, openReminders, openGallery };
}
