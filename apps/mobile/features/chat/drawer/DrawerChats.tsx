import { useState, type ComponentProps } from "react";

import { ChatCalendar } from "@/features/chat/drawer/ChatCalendar";
import { DrawerChatFlashList } from "@/features/chat/drawer/DrawerChatFlashList";

/** The drawer's chats, and the calendar a month's heading opens over them. */
export function DrawerChats(props: Omit<ComponentProps<typeof DrawerChatFlashList>, "onOpenCalendar">) {
  const [day, setDay] = useState<Date | null>(null);
  return (
    <>
      <DrawerChatFlashList {...props} onOpenCalendar={setDay} />
      <ChatCalendar day={day} onOpenChat={props.onOpenChat} onClose={() => setDay(null)} />
    </>
  );
}
