import { render } from "@testing-library/react-native";

import { DrawingFailed } from "@/components/rich/DrawingFailed";
import { lightTheme as mockLightTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";

jest.mock("@/lib/theme/colors", () => ({
  ...jest.requireActual("@/lib/theme/colors"),
  useTheme: () => mockLightTheme,
}));

it("says a failed drawing quietly, never in the error's red", async () => {
  const view = await render(<DrawingFailed inset message="Couldn't draw this" testID="note" />);
  expect(view.getByText("Couldn't draw this")).toHaveStyle({ color: mockLightTheme.textSecondary });
  expect(view.getByTestId("note")).toHaveStyle({ padding: Space.md });
});
