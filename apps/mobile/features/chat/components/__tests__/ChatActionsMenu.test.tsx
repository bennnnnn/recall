import { fireEvent, render } from "@testing-library/react-native";

import { ChatActionsMenu } from "@/features/chat/components/ChatActionsMenu";
import { menuItemRole } from "@/ui/controls/a11yRoles";

jest.mock("react-native-safe-area-context", () => ({
  useSafeAreaInsets: () => ({ top: 47, bottom: 34, left: 0, right: 0 }),
}));

jest.mock("@/lib/theme/reduceMotion", () => ({
  useReduceMotion: () => false,
}));

const baseProps = {
  visible: true,
  title: "Trip ideas",
  pinned: false,
  archived: false,
  onClose: jest.fn(),
  onShare: jest.fn(),
  onRename: jest.fn(),
  onTogglePin: jest.fn(),
  onToggleArchive: jest.fn(),
  onDelete: jest.fn(),
};

describe("ChatActionsMenu", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("renders a popover menu under the chat title", async () => {
    const { getByRole, getByText } = await render(<ChatActionsMenu {...baseProps} />);

    expect(getByRole(menuItemRole(), { name: "common.share" })).toBeTruthy();
    expect(getByText("Trip ideas")).toBeTruthy();
  });

  // The owner, 2026-12-23: live talk left the composer for the chat's ⋮, its first row.
  it("starts live talk from its first row, when the chat header offers it", async () => {
    const onLiveTalk = jest.fn();
    const { getAllByRole, getByRole } = await render(
      <ChatActionsMenu {...baseProps} liveTalk={{ onPress: onLiveTalk, disabled: false }} />,
    );

    expect(getAllByRole(menuItemRole())[0]).toBe(getByRole(menuItemRole(), { name: "chat.live_talk_a11y" }));
    await fireEvent.press(getByRole(menuItemRole(), { name: "chat.live_talk_a11y" }));
    expect(onLiveTalk).toHaveBeenCalledTimes(1);
  });

  // A row coming or going under an open menu would move Share under the finger.
  it("keeps a waiting Live talk in its place, greyed, its tap doing nothing", async () => {
    const onLiveTalk = jest.fn();
    const { getAllByRole, getByRole } = await render(
      <ChatActionsMenu {...baseProps} liveTalk={{ onPress: onLiveTalk, disabled: true }} />,
    );
    const row = getByRole(menuItemRole(), { name: "chat.live_talk_a11y" });
    expect(getAllByRole(menuItemRole())[0]).toBe(row);
    expect(row.props.accessibilityState).toMatchObject({ disabled: true });
    await fireEvent.press(row);
    expect(onLiveTalk).not.toHaveBeenCalled();
  });

  it("has no live talk row where none is offered (a drawer row's menu)", async () => {
    const { queryByRole } = await render(<ChatActionsMenu {...baseProps} />);

    expect(queryByRole(menuItemRole(), { name: "chat.live_talk_a11y" })).toBeNull();
  });

  // The tap opens the call, which takes the row away: the card fading out keeps it.
  it("fades out with the rows it showed", async () => {
    const view = await render(<ChatActionsMenu {...baseProps} liveTalk={{ onPress: jest.fn(), disabled: false }} />);
    await view.rerender(<ChatActionsMenu {...baseProps} visible={false} />);

    // Still on screen while it fades, with the row the tap took away.
    const row = (name: string) => view.queryByRole(menuItemRole(), { name, includeHiddenElements: true });
    expect(row("common.share")).toBeTruthy();
    expect(row("chat.live_talk_a11y")).toBeTruthy();
  });

  it("dismisses when the page behind is tapped", async () => {
    const onClose = jest.fn();
    const { getByTestId } = await render(
      <ChatActionsMenu {...baseProps} onClose={onClose} />,
    );

    await fireEvent.press(getByTestId("chat-actions-menu-scrim", { includeHiddenElements: true }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("closes, then runs the action", async () => {
    const order: string[] = [];
    const onClose = jest.fn(() => order.push("close"));
    const onDelete = jest.fn(() => order.push("delete"));
    const { getByRole } = await render(
      <ChatActionsMenu {...baseProps} onClose={onClose} onDelete={onDelete} />,
    );

    await fireEvent.press(getByRole(menuItemRole(), { name: "common.delete" }));
    expect(order).toEqual(["close", "delete"]);
  });

  it("offers Unpin with the pin-off glyph for a pinned chat", async () => {
    const { getByRole } = await render(<ChatActionsMenu {...baseProps} pinned />);
    expect(getByRole(menuItemRole(), { name: "chat.unpin" })).toBeTruthy();
  });

  it("shows Select when onSelectChats is provided", async () => {
    const onSelectChats = jest.fn();
    const { getByText } = await render(
      <ChatActionsMenu {...baseProps} onSelectChats={onSelectChats} />,
    );

    expect(getByText("drawer.select")).toBeTruthy();
    await fireEvent.press(getByText("drawer.select"));
    expect(onSelectChats).toHaveBeenCalledTimes(1);
  });

  it("hides Select when onSelectChats is omitted", async () => {
    const { queryByText } = await render(<ChatActionsMenu {...baseProps} />);
    expect(queryByText("drawer.select")).toBeNull();
  });

  it("does not include Models — that lives in Settings", async () => {
    const { queryByText } = await render(<ChatActionsMenu {...baseProps} />);
    expect(queryByText("settings.model")).toBeNull();
  });

  it("shows Export PDF when onExportPdf is provided", async () => {
    const onExportPdf = jest.fn();
    const { getByText } = await render(
      <ChatActionsMenu {...baseProps} onExportPdf={onExportPdf} />,
    );

    expect(getByText("chat.export_pdf")).toBeTruthy();
    await fireEvent.press(getByText("chat.export_pdf"));
    expect(onExportPdf).toHaveBeenCalledTimes(1);
  });

  it("hides Export PDF when onExportPdf is omitted", async () => {
    const { queryByText } = await render(<ChatActionsMenu {...baseProps} />);
    expect(queryByText("chat.export_pdf")).toBeNull();
  });
});

it("offers Unarchive before Pin for an archived conversation", async () => {
  const view = await render(<ChatActionsMenu {...baseProps} archived />);
  expect(view.queryByText("chat.pin")).toBeNull();
  expect(view.queryByText("chat.unpin")).toBeNull();
  expect(view.getByText("chat.unarchive")).toBeTruthy();
  await view.rerender(<ChatActionsMenu {...baseProps} archived={false} />);
  expect(view.getByText("chat.pin")).toBeTruthy();
});
