import { render } from "@testing-library/react-native";

import { DrawerNavLinks } from "@/features/chat/drawer/DrawerNavLinks";
import { makeConversationListStyles } from "@/features/chat/drawer/conversationListStyles";
import { makeConversationRowStyles } from "@/features/chat/drawer/ConversationRow";
import { darkTheme, lightTheme } from "@/lib/theme/colors";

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

it("aligns both shortcut icons with the wordmark and conversation titles", () => {
  const { navRow, header } = makeConversationListStyles(lightTheme);
  const { row } = makeConversationRowStyles(lightTheme);
  const inset = navRow.marginHorizontal + navRow.paddingHorizontal;
  expect(inset).toBe(header.paddingHorizontal);
  expect(inset).toBe(row.paddingHorizontal);
});

it("keeps the red count on the To-do icon", async () => {
  const view = await render(
    <DrawerNavLinks
      styles={makeConversationListStyles(lightTheme)}
      showIndicator
      unseenCount={3}
      onReminders={jest.fn()}
      onGallery={jest.fn()}
    />,
  );
  const count = view.getByText("3", { includeHiddenElements: true });
  expect(count.parent).toHaveStyle({ backgroundColor: lightTheme.danger, position: "absolute" });
});

it.each([lightTheme, darkTheme])("keeps the drawer and its bars on the same $scheme background", (theme) => {
  const { root, chromeBar, selectionBar } = makeConversationListStyles(theme);
  for (const style of [root, chromeBar, selectionBar]) {
    expect(style.backgroundColor).toBe(theme.isDark ? theme.elevated : theme.bg);
  }
  expect(makeConversationRowStyles(theme).rowActive.backgroundColor).toBe(theme.control);
});
