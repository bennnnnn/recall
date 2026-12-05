import type { ReactNode } from "react";
import { Text } from "react-native";
import { render } from "@testing-library/react-native";

import { MarkdownErrorBoundary } from "@/features/chat/components/MarkdownErrorBoundary";
import { reportBoundaryError } from "@/lib/sentry";

jest.mock("@/lib/sentry", () => ({ reportBoundaryError: jest.fn() }));

jest.mock("@/components/markdown/FallbackMarkdown", () => ({
  FallbackMarkdown: () => {
    throw new Error("fallback boom");
  },
}));

function Boom(): ReactNode {
  throw new Error("rich boom");
}

describe("MarkdownErrorBoundary", () => {
  const warn = jest.spyOn(console, "warn").mockImplementation(() => undefined);
  const error = jest.spyOn(console, "error").mockImplementation(() => undefined);

  afterAll(() => {
    warn.mockRestore();
    error.mockRestore();
  });

  beforeEach(() => jest.mocked(reportBoundaryError).mockClear());

  it("renders plain text when FallbackMarkdown also throws, and reports each crash as its own", async () => {
    const { getByText } = await render(
      <MarkdownErrorBoundary resetKey="1" content="plain bubble copy">
        <Boom />
      </MarkdownErrorBoundary>,
    );
    expect(getByText("plain bubble copy")).toBeTruthy();
    const reports = jest.mocked(reportBoundaryError).mock.calls.map(([area, error]) => [area, error.message]);
    // React commits the inner (fallback) boundary's catch first; each crash is reported once.
    expect(reports).toHaveLength(2);
    expect(reports).toEqual(
      expect.arrayContaining([
        ["markdown", "rich boom"],
        ["markdown_fallback", "fallback boom"],
      ]),
    );
  });

  it("renders children when markdown does not throw", async () => {
    const { getByText } = await render(
      <MarkdownErrorBoundary resetKey="ok" content="unused">
        <Text>ok children</Text>
      </MarkdownErrorBoundary>,
    );
    expect(getByText("ok children")).toBeTruthy();
    expect(reportBoundaryError).not.toHaveBeenCalled();
  });
});
