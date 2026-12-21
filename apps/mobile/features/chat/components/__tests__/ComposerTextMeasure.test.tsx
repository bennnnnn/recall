import { fireEvent, render, screen } from "@testing-library/react-native";

import { ComposerTextMeasure } from "@/features/chat/components/ComposerTextMeasure";

const layout = (height: number) => ({ nativeEvent: { layout: { x: 0, y: 0, width: 280, height } } });

// The one copy of the same-height skip (review of #3154): a letter that stays on its line
// reports nothing, so the field's layout hook does not render for it.
it("reports a measure only when the text's height changes", async () => {
  const onMeasure = jest.fn();
  await render(<ComposerTextMeasure text="Hello there" width={280} onMeasure={onMeasure} />);
  const measure = screen.getByTestId("composer-text-measure", { includeHiddenElements: true });
  fireEvent(measure, "layout", layout(23.4));
  fireEvent(measure, "layout", layout(23.9)); // rounds to the same 24
  expect(onMeasure).toHaveBeenCalledTimes(1);
  expect(onMeasure).toHaveBeenLastCalledWith({ height: 24 });
  fireEvent(measure, "layout", layout(48));
  expect(onMeasure).toHaveBeenCalledTimes(2);
  expect(onMeasure).toHaveBeenLastCalledWith({ height: 48 });
});
