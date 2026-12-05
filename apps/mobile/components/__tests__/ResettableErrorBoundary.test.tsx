import { render } from "@testing-library/react-native";
import { Text } from "react-native";

import { ResettableErrorBoundary } from "@/components/ResettableErrorBoundary";
import { reportBoundaryError } from "@/lib/sentry";

jest.mock("@/lib/sentry", () => ({ reportBoundaryError: jest.fn() }));

function Boom({ fail }: { fail: boolean }) {
  if (fail) throw new Error("render failed");
  return <Text>drawn</Text>;
}

declare const global: { __DEV__: boolean };

describe("ResettableErrorBoundary", () => {
  let warn: jest.SpyInstance;
  let error: jest.SpyInstance;
  beforeEach(() => {
    jest.clearAllMocks();
    warn = jest.spyOn(console, "warn").mockImplementation(() => {});
    // React logs the caught error itself; it is not what this test reads.
    error = jest.spyOn(console, "error").mockImplementation(() => {});
  });
  afterEach(() => {
    warn.mockRestore();
    error.mockRestore();
  });

  it("draws its fallback, reports the crash once by area, and starts clean on a new key", async () => {
    const view = await render(
      <ResettableErrorBoundary area="html_preview" resetKey="a" fallback={<Text>fallback</Text>}>
        <Boom fail />
      </ResettableErrorBoundary>,
    );
    expect(view.getByText("fallback")).toBeTruthy();
    expect(reportBoundaryError).toHaveBeenCalledTimes(1);
    expect(reportBoundaryError).toHaveBeenCalledWith("html_preview", expect.any(Error), expect.any(String));

    await view.rerender(
      <ResettableErrorBoundary area="html_preview" resetKey="b" fallback={<Text>fallback</Text>}>
        <Boom fail={false} />
      </ResettableErrorBoundary>,
    );
    expect(view.getByText("drawn")).toBeTruthy();
  });

  it("sends the crash to its own report when it has one", async () => {
    const report = jest.fn();
    await render(
      <ResettableErrorBoundary area="fence" resetKey="a" report={report} fallback={null}>
        <Boom fail />
      </ResettableErrorBoundary>,
    );
    expect(report).toHaveBeenCalledWith(expect.any(Error), expect.any(String));
    expect(reportBoundaryError).not.toHaveBeenCalled();
  });

  it("logs nothing in a release build", async () => {
    const dev = global.__DEV__;
    global.__DEV__ = false;
    try {
      await render(
        <ResettableErrorBoundary area="message_row" resetKey="a" fallback={null}>
          <Boom fail />
        </ResettableErrorBoundary>,
      );
    } finally {
      global.__DEV__ = dev;
    }
    expect(warn).not.toHaveBeenCalled();
    expect(reportBoundaryError).toHaveBeenCalledTimes(1);
  });
});
