import { notifyOfflineSendBlocked } from "@/lib/offlineSendFeedback";

describe("notifyOfflineSendBlocked", () => {
  it("warns and runs the blocked callback, and does not throw without one", () => {
    const warn = jest.fn();
    const blocked = jest.fn();
    notifyOfflineSendBlocked({ warn, onBlocked: blocked });
    expect(warn).toHaveBeenCalledTimes(1);
    expect(blocked).toHaveBeenCalledTimes(1);

    expect(() => notifyOfflineSendBlocked({ warn })).not.toThrow();
    expect(warn).toHaveBeenCalledTimes(2);
  });
});
