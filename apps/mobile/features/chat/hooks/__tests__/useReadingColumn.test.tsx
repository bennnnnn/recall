import { renderHook } from "@testing-library/react-native";

import { useListContentStyle, useReadingColumnStyle } from "@/features/chat/hooks/useReadingColumn";
import { useReadingWidth } from "@/hooks/useReadingWidth";
import { Space } from "@/lib/theme/space";

jest.mock("react-native/Libraries/Utilities/useWindowDimensions", () => ({
  __esModule: true,
  default: jest.fn(),
}));

const windowSize = (
  jest.requireMock("react-native/Libraries/Utilities/useWindowDimensions") as { default: jest.Mock }
).default;

function withWindow(width: number) {
  windowSize.mockReturnValue({ width, height: 1000, scale: 2, fontScale: 1 });
}

async function current<T>(hook: () => T): Promise<T> {
  return (await renderHook(hook)).result.current;
}

afterEach(() => windowSize.mockReset());

describe("the chat's reading column (review of #3014)", () => {
  const base = { paddingHorizontal: Space.md };

  it("pads the composer and the list into the column on a landscape iPad", async () => {
    withWindow(1210);
    const composer = await current(() => useReadingColumnStyle(base, Space.md, true));
    expect(composer).toEqual([base, { paddingHorizontal: Space.md + 225 }]);
    const list = await current(() => useListContentStyle(base, 10, 20));
    expect(list).toEqual([base, { paddingTop: 10, paddingBottom: 20, paddingHorizontal: 225 }]);
    expect(await current(() => useReadingWidth())).toBe(760);
  });

  it("keeps the composer full width while the maths pad is open", async () => {
    withWindow(1210);
    expect(await current(() => useReadingColumnStyle(base, Space.md, false))).toBe(base);
  });

  it("changes nothing on a phone", async () => {
    withWindow(390);
    expect(await current(() => useReadingColumnStyle(base, Space.md, true))).toBe(base);
    expect(await current(() => useReadingWidth())).toBe(390);
  });
});
