import { render } from "@testing-library/react-native";

import { DrawerNavLinks } from "@/features/chat/drawer/DrawerNavLinks";
import { makeConversationListStyles } from "@/features/chat/drawer/conversationListStyles";
import { makeConversationRowStyles } from "@/features/chat/drawer/ConversationRow";
import { lightTheme } from "@/lib/theme/colors";

jest.mock("@/lib/haptics", () => ({ tap: jest.fn() }));

// The owner (2026-12-05): To-do and Library read as navigation, in the chat titles' weight
// and ink, their icons in that ink too.
it("draws To-do and Library as the chat titles are drawn", async () => {
  const view = await render(
    <DrawerNavLinks
      styles={makeConversationListStyles(lightTheme)}
      showIndicator={false}
      unseenCount={0}
      onReminders={jest.fn()}
      onGallery={jest.fn()}
    />,
  );
  const { title } = makeConversationRowStyles(lightTheme);
  for (const label of ["drawer.reminders", "gallery.title"]) {
    expect(view.getByText(label)).toHaveStyle({ fontWeight: title.fontWeight, color: title.color });
  }
  const icons = JSON.stringify(view.toJSON()).match(/"name":"(calendar|image)"[^}]*?"color":"([^"]+)"/g) ?? [];
  expect(icons).toHaveLength(2);
  for (const icon of icons) expect(icon).toContain(`"color":"${lightTheme.text}"`);
  // One box each, so the two labels start at the same place.
  const { navIconWrap } = makeConversationListStyles(lightTheme);
  expect(JSON.stringify(view.toJSON()).split(JSON.stringify(navIconWrap))).toHaveLength(3);
});
