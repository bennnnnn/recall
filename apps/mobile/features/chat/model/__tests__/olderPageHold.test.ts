import type { Message } from "@/lib/api";
import {
  HOLD_IDLE, readHeldRows, stepOlderHold, type HeldRows, type OlderHold, type OlderHoldEvent,
} from "@/features/chat/model/olderPageHold";
import { IMAGE_GEN_PENDING_ASSISTANT_ID } from "@/features/images/model/imageGenMessages";

const HELD: OlderHold = { phase: "held" };
const released = (key: string): OlderHold => ({ phase: "released", key });
const rows = (key: string, more: Partial<HeldRows> = {}): HeldRows => ({ key, overflows: true, trimPending: false, ...more });
const SETTLED = rows("");
const STREAMING = rows("local-1 streaming");
const STALLED = rows("local-1 streamed-1");

// Every state × event of the "Load earlier" hold (review of #3166): the table is the contract
// the comment in model/olderPageHold.ts writes down.
it.each<[string, OlderHold, OlderHoldEvent, OlderHold, boolean]>([
  // idle
  ["idle, tap, settled: read", HOLD_IDLE, { type: "tap", rows: SETTLED }, HOLD_IDLE, true],
  ["idle, tap, unsettled, page fits: read", HOLD_IDLE, { type: "tap", rows: rows("streaming", { overflows: false }) }, HOLD_IDLE, true],
  ["idle, tap, unsettled, page overflows: held", HOLD_IDLE, { type: "tap", rows: STREAMING }, HELD, false],
  ["idle, rows change: idle", HOLD_IDLE, { type: "rows", rows: STREAMING }, HOLD_IDLE, false],
  ["idle, rows settle: idle", HOLD_IDLE, { type: "rows", rows: SETTLED }, HOLD_IDLE, false],
  ["idle, stale stall: idle", HOLD_IDLE, { type: "stalled", rows: STALLED }, HOLD_IDLE, false],
  ["idle, drop: idle", HOLD_IDLE, { type: "drop" }, HOLD_IDLE, false],
  // held
  ["held, tap again: held", HELD, { type: "tap", rows: STREAMING }, HELD, false],
  ["held, stream grows or key changes: held", HELD, { type: "rows", rows: STALLED }, HELD, false],
  ["held, settled, trim pending: held", HELD, { type: "rows", rows: rows("", { trimPending: true }) }, HELD, false],
  ["held, settled and trimmed: read", HELD, { type: "rows", rows: SETTLED }, HOLD_IDLE, true],
  ["held, stalled: released and read", HELD, { type: "stalled", rows: STALLED }, released(STALLED.key), true],
  ["held, stall timer after settle: held", HELD, { type: "stalled", rows: rows("", { trimPending: true }) }, HELD, false],
  ["held, drop (reset, window around a hit): idle", HELD, { type: "drop" }, HOLD_IDLE, false],
  // released
  ["released, tap, same rows: read", released(STALLED.key), { type: "tap", rows: STALLED }, released(STALLED.key), true],
  ["released, tap, other rows overflowing: held", released(STALLED.key), { type: "tap", rows: STREAMING }, HELD, false],
  ["released, tap, settled: read, idle", released(STALLED.key), { type: "tap", rows: SETTLED }, HOLD_IDLE, true],
  ["released, rows unchanged: released", released(STALLED.key), { type: "rows", rows: STALLED }, released(STALLED.key), false],
  ["released, rows settle: idle", released(STALLED.key), { type: "rows", rows: SETTLED }, HOLD_IDLE, false],
  ["released, other rows (a new turn): idle", released(STALLED.key), { type: "rows", rows: STREAMING }, HOLD_IDLE, false],
  ["released, stale stall: released", released(STALLED.key), { type: "stalled", rows: STALLED }, released(STALLED.key), false],
  ["released, drop: idle", released(STALLED.key), { type: "drop" }, HOLD_IDLE, false],
])("%s", (_name, from, event, to, read) => {
  expect(stepOlderHold(from, event)).toEqual({ hold: to, read });
});

const id = (n: number) => `0190a000-0000-7000-8000-${String(n).padStart(12, "0")}`;
const saved = (n: number): Message => ({ id: id(n), role: n % 2 ? "assistant" : "user", content: `m${n}`, model: null, created_at: "t" });
const thread = (count: number) => Array.from({ length: count }, (_, i) => saved(i));

describe("readHeldRows", () => {
  it("names the unsettled rows, and a page that would take the thread past the window", () => {
    const sent = { ...saved(1000), id: "local-1", role: "user" as const };
    const read = readHeldRows([...thread(278), sent, { ...saved(1001), id: "streamed-1", content: "abc" }], true);
    expect(read).toEqual({ key: "local-1 streamed-1", overflows: false, trimPending: true, live: false,
      progress: "local-1:5 streamed-1:3" });
    // 281 rows and a page of 40 pass the 320-row window.
    expect(readHeldRows([...thread(280), sent], false).overflows).toBe(true);
    expect(readHeldRows(thread(300), false).key).toBe("");
  });

  it.each(["streaming", IMAGE_GEN_PENDING_ASSISTANT_ID])("calls a %s row live", (rowId) => {
    expect(readHeldRows([...thread(10), { ...saved(11), id: rowId }], false).live).toBe(true);
  });

  it("counts a stream's words as progress", () => {
    const at = (content: string) => readHeldRows([...thread(10), { ...saved(11), id: "streaming", content }], false).progress;
    expect(at("Hel")).not.toBe(at("Hello"));
  });
});
