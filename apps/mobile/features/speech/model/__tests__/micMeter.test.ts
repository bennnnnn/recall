import { startMicMeter } from "@/features/speech/model/micMeter";

it("samples again only after the previous WebRTC stats request settles", async () => {
  jest.useFakeTimers();
  let finish!: (level: number) => void;
  const read = jest.fn(() => new Promise<number>((resolve) => { finish = resolve; }));
  const report = jest.fn();
  const timer = startMicMeter(100, read, () => report);
  try {
    await jest.advanceTimersByTimeAsync(950);
    expect(read).toHaveBeenCalledTimes(1);
    finish(0.5);
    await jest.advanceTimersByTimeAsync(50);
    expect(report).toHaveBeenCalledWith(0.5);
    expect(read).toHaveBeenCalledTimes(2);
    finish(0);
  } finally {
    clearInterval(timer);
    jest.useRealTimers();
  }
});
