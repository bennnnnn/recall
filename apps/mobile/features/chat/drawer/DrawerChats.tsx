import { useCallback, useState, type ComponentProps } from "react";
import { useFocusEffect, useLocalSearchParams } from "expo-router";

import { useDrawerOpen } from "@/contexts/DrawerContext";
import { ChatCalendar } from "@/features/chat/drawer/ChatCalendar";
import { getActiveChatIdGlobal } from "@/features/chat/drawer/drawer";
import { DrawerChatFlashList } from "@/features/chat/drawer/DrawerChatFlashList";

/** The drawer's chats, and the calendar a month's heading opens over them. */
export function DrawerChats(props: Omit<ComponentProps<typeof DrawerChatFlashList>, "onOpenCalendar">) {
  const isOpen = useDrawerOpen();
  const [day, setDay] = useState<Date | null>(null);
  // A drawer closed under it (a file shared into the app) takes the calendar with it.
  if (!isOpen && day) setDay(null);
  // So does another chat opened under it, by a tapped notification on this same screen; a new
  // chat getting its id is the same chat, already the open one.
  const { chatId } = useLocalSearchParams<{ chatId?: string }>();
  const [openChat, setOpenChat] = useState(chatId);
  if (openChat !== chatId) {
    setOpenChat(chatId);
    if (chatId && chatId !== getActiveChatIdGlobal()) setDay(null);
  }
  // And another screen over the drawer's.
  useFocusEffect(useCallback(() => () => setDay(null), []));
  return (
    <>
      <DrawerChatFlashList {...props} onOpenCalendar={setDay} />
      <ChatCalendar day={day} onOpenChat={props.onOpenChat} onClose={() => setDay(null)} />
    </>
  );
}
