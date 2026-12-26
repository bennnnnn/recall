import { render } from "@testing-library/react-native";

import { MarkdownContent } from "@/components/markdown/MarkdownContent";
import { lightTheme } from "@/lib/theme/colors";

jest.mock("@/components/markdown/LinkPreviewCard", () => ({ LinkPreviewCard: "LinkPreviewCard" }));
jest.mock("@/components/markdown/WebPreviewCodeBlock", () => ({ WebPreviewCodeBlock: "WebPreviewCodeBlock" }));
jest.mock("expo-web-browser", () => ({ openBrowserAsync: jest.fn() }));
jest.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "file:///cache/",
  writeAsStringAsync: jest.fn(),
  EncodingType: { UTF8: "utf8" },
}));

it.each([
  ["a sent bubble", true, lightTheme.bubbleLink],
  ["a reply", false, lightTheme.link],
])("draws a link in %s in its own blue", async (_where, compact, color) => {
  const { getByText } = await render(
    <MarkdownContent content="see [the page](https://example.com/a) please" compact={compact} />,
  );
  expect(getByText("the page")).toHaveStyle({ color });
});
