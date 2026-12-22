import { fireEvent, render } from "@testing-library/react-native";
import { Text } from "react-native";

import { FullScreenModal } from "../FullScreenModal";
import { resetFullScreenOpenForTest, useFullScreenOpen } from "../fullScreenOpen";

function OpenProbe() {
  return <Text>{useFullScreenOpen() ? "covered" : "clear"}</Text>;
}

describe("FullScreenModal", () => {
  it("closes on VoiceOver's escape scrub, as on Android back", async () => {
    const onClose = jest.fn();
    const { getByTestId, getByText } = await render(
      <FullScreenModal visible onRequestClose={onClose}>
        <Text>page</Text>
      </FullScreenModal>,
    );

    expect(getByText("page")).toBeOnTheScreen();
    await fireEvent(getByTestId("full-screen-modal-page"), "accessibilityEscape");
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  // Review of #3173: the screen under a full-screen page is unseen while any page shows.
  it("counts itself open while visible, and no longer once hidden or unmounted", async () => {
    resetFullScreenOpenForTest();
    const page = (first: boolean, second: boolean, mounted = true) => (
      <>
        <OpenProbe />
        {mounted ? <FullScreenModal visible={first} onRequestClose={jest.fn()}><Text>a</Text></FullScreenModal> : null}
        <FullScreenModal visible={second} onRequestClose={jest.fn()}><Text>b</Text></FullScreenModal>
      </>
    );
    const view = await render(page(false, false));
    expect(view.getByText("clear")).toBeOnTheScreen();
    await view.rerender(page(true, true));
    expect(view.getByText("covered")).toBeOnTheScreen();
    await view.rerender(page(true, false));
    expect(view.getByText("covered")).toBeOnTheScreen();
    await view.rerender(page(true, false, false));
    expect(view.getByText("clear")).toBeOnTheScreen();
  });
});
