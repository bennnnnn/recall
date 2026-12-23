import { withTransferDeadline } from "@/features/attachments/model/transferDeadline";

// Review of #3190: `abandoned` hands over a native operation the wait gave up on, so cleanup can
// wait for it; an operation that ended by itself is handed over never.
describe("withTransferDeadline", () => {
  it("hands over an operation the caller's Cancel left running, settling when it does", async () => {
    const caller = new AbortController();
    let land = () => {};
    const abandoned = jest.fn();
    const job = withTransferDeadline(caller.signal, () => new Promise<void>((resolve) => { land = resolve; }),
      30_000, undefined, abandoned);
    caller.abort();
    await expect(job).rejects.toMatchObject({ name: "AbortError" });
    expect(abandoned).toHaveBeenCalledTimes(1);
    let settled = false;
    void (abandoned.mock.calls[0][0] as Promise<void>).then(() => { settled = true; });
    await Promise.resolve();
    expect(settled).toBe(false);
    land();
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(settled).toBe(true);
  });

  it.each([
    ["fails by itself", () => Promise.reject(new Error("refused"))],
    ["succeeds", () => Promise.resolve("ok")],
  ])("hands over nothing for an operation that %s", async (_name, run) => {
    const abandoned = jest.fn();
    await withTransferDeadline(undefined, run, 30_000, undefined, abandoned).catch(() => "failed");
    expect(abandoned).not.toHaveBeenCalled();
  });
});
