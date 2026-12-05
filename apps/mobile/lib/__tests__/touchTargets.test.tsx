/**
 * Small press targets reach 44pt (Apple HIG, WCAG 2.5.5) with hitSlop where the drawing
 * stays smaller. Heights are read from styles at the default text size (support/touchTarget).
 */
import { render } from "@testing-library/react-native";
import { StyleSheet } from "react-native";

import { ChatQuotaNudge } from "@/features/chat/components/ChatQuotaNudge";
import { makeChatScreenStyles } from "@/features/chat/components/chatScreenStyles";
import { ScannerSubjectSwitcher } from "@/features/scanner/components/ScannerSubjectSwitcher";
import { SCANNER_SUBJECTS } from "@/lib/scanner/subjects";
import { lightTheme } from "@/lib/theme/colors";
import { Button } from "@/ui/controls/Button";
import { SearchField } from "@/ui/controls/SearchField";
import { SegmentedControl } from "@/ui/controls/SegmentedControl";

import { touchTargetHeight } from "./support/touchTarget";

const MIN_TOUCH = 44;
const BUTTON_VARIANTS = ["primary", "secondary", "outline", "ghost", "destructive", "media", "bubble"] as const;

describe("touch targets", () => {
  it("the quota nudge's Upgrade and close reach 44pt", async () => {
    const view = await render(
      <ChatQuotaNudge
        styles={makeChatScreenStyles(lightTheme)}
        theme={lightTheme}
        bottomOffset={0}
        label="2 messages left today"
        onUpgrade={jest.fn()}
        onDismiss={jest.fn()}
      />,
    );
    const [, upgrade] = view.getAllByRole("button");
    expect(touchTargetHeight(upgrade!)).toBeGreaterThanOrEqual(MIN_TOUCH);
    expect(touchTargetHeight(view.getByLabelText("common.cancel"))).toBeGreaterThanOrEqual(MIN_TOUCH);
  });

  it("a search field's clear button reaches 44pt", async () => {
    const view = await render(
      <SearchField value="cats" onChangeText={jest.fn()} placeholder="Search" onClear={jest.fn()} clearAccessibilityLabel="Clear" />,
    );
    expect(touchTargetHeight(view.getByLabelText("Clear"))).toBeGreaterThanOrEqual(MIN_TOUCH);
  });

  it("a segment reaches 44pt", async () => {
    const view = await render(
      <SegmentedControl
        segments={[
          { key: "a", label: "A" },
          { key: "b", label: "B" },
        ]}
        value="a"
        onChange={jest.fn()}
      />,
    );
    expect(touchTargetHeight(view.getByRole("radio", { name: "A" }))).toBeGreaterThanOrEqual(MIN_TOUCH);
  });

  it("a scanner subject tab reaches 44pt and grows with its label instead of clipping it", async () => {
    const view = await render(<ScannerSubjectSwitcher value="math" onChange={jest.fn()} />);
    for (const subject of SCANNER_SUBJECTS) {
      const tab = view.getByTestId(`scanner-subject-${subject}`);
      expect(touchTargetHeight(tab)).toBeGreaterThanOrEqual(MIN_TOUCH);
      expect(StyleSheet.flatten(tab.props.style).height).toBeUndefined();
    }
  });

  it.each(BUTTON_VARIANTS)("a small %s button reaches 44pt", async (variant) => {
    const view = await render(<Button title="Open To-do" size="sm" variant={variant} onPress={jest.fn()} />);
    const button = view.getByRole("button", { name: "Open To-do" });
    expect(touchTargetHeight(button)).toBeGreaterThanOrEqual(MIN_TOUCH);
  });
});
