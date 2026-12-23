import type { Message } from "@/lib/api";
import {
  HOLD_IDLE, readHeldRows, stepOlderHold, type HeldRows, type OlderHold, type OlderHoldEvent,
} from "@/features/chat/model/olderPageHold";
import { IMAGE_GEN_PENDING_ASSISTANT_ID } from "@/features/images/model/imageGenMessages";

const HELD: OlderHold = { phase: "held", stalled: "" };
const given = (stalled: string, phase: OlderHold["phase"] = "idle"): OlderHold => ({ phase, stalled });
const rows = (key: string, more: Partial<HeldRows> = {}): HeldRows => ({ key, overflows: true, trimPending: false, ...more });
const SETTLED = rows("");
const STREAMING = rows("local-1 streaming");
const STALLED = rows("local-1 streamed-1");
// A later turn above the stalled rows: its message sent, its reply streaming.
const ABOVE_STALLED = rows("local-1 streamed-1 local-2 streaming");

// Every state × event of the "Load earlier" hold (review of #3166): the table is the contract
// the comment in model/olderPageHold.ts writes down.
it.each<[string, OlderHold, OlderHoldEvent, OlderHold, boolean]>([
  // idle, nothing stalled
  ["idle, tap, settled: read", HOLD_IDLE, { type: "tap", rows: SETTLED }, HOLD_IDLE, true],
  ["idle, tap, unsettled, page fits: read", HOLD_IDLE, { type: "tap", rows: rows("streaming", { overflows: false }) }, HOLD_IDLE, true],
  ["idle, tap, unsettled, page overflows: held", HOLD_IDLE, { type: "tap", rows: STREAMING }, HELD, false],
  ["idle, rows change: idle", HOLD_IDLE, { type: "rows", rows: STREAMING, topSeen: true }, HOLD_IDLE, false],
  ["idle, rows settle: idle", HOLD_IDLE, { type: "rows", rows: SETTLED, topSeen: true }, HOLD_IDLE, false],
  ["idle, stale stall: idle", HOLD_IDLE, { type: "stalled", rows: STALLED, topSeen: true }, HOLD_IDLE, false],
  ["idle, drop: idle", HOLD_IDLE, { type: "drop" }, HOLD_IDLE, false],
  // held
  ["held, tap again: held", HELD, { type: "tap", rows: STREAMING }, HELD, false],
  ["held, stream grows or key changes: held", HELD, { type: "rows", rows: STALLED, topSeen: true }, HELD, false],
  ["held, settled, trim pending: held", HELD, { type: "rows", rows: rows("", { trimPending: true }), topSeen: true }, HELD, false],
  ["held, settled and trimmed: read", HELD, { type: "rows", rows: SETTLED, topSeen: true }, HOLD_IDLE, true],
  // Round 7: the reader went down to the reply; reading now would take the newest rows' place.
  ["held, settled and trimmed, top not seen: idle, nothing read", HELD, { type: "rows", rows: SETTLED, topSeen: false }, HOLD_IDLE, false],
  ["held, stalled: rows stalled, read", HELD, { type: "stalled", rows: STALLED, topSeen: true }, given(STALLED.key), true],
  ["held, stalled, top not seen: rows stalled, nothing read", HELD, { type: "stalled", rows: STALLED, topSeen: false }, given(STALLED.key), false],
  ["held, still waiting, top not seen: held", HELD, { type: "rows", rows: STREAMING, topSeen: false }, HELD, false],
  ["held, stall timer after settle: held", HELD, { type: "stalled", rows: rows("", { trimPending: true }), topSeen: true }, HELD, false],
  ["held, drop (reset, window around a hit): idle", HELD, { type: "drop" }, HOLD_IDLE, false],
  // idle, rows stalled
  ["stalled, tap, same rows: read", given(STALLED.key), { type: "tap", rows: STALLED }, given(STALLED.key), true],
  ["stalled, tap, other rows overflowing: held", given(STALLED.key), { type: "tap", rows: STREAMING }, given("local-1", "held"), false],
  ["stalled, tap, settled: read, forgotten", given(STALLED.key), { type: "tap", rows: SETTLED }, HOLD_IDLE, true],
  ["stalled, rows unchanged: kept", given(STALLED.key), { type: "rows", rows: STALLED, topSeen: true }, given(STALLED.key), false],
  ["stalled, rows settle: forgotten", given(STALLED.key), { type: "rows", rows: SETTLED, topSeen: true }, HOLD_IDLE, false],
  ["stalled, one row settles: the other kept", given(STALLED.key), { type: "rows", rows: rows("streamed-1"), topSeen: true }, given("streamed-1"), false],
  ["stalled, a later turn above them: kept", given(STALLED.key), { type: "rows", rows: ABOVE_STALLED, topSeen: true }, given(STALLED.key), false],
  ["stalled, tap with a turn above them: held for it alone", given(STALLED.key), { type: "tap", rows: ABOVE_STALLED }, given(STALLED.key, "held"), false],
  ["stalled, stale stall: kept", given(STALLED.key), { type: "stalled", rows: STALLED, topSeen: true }, given(STALLED.key), false],
  ["stalled, drop: forgotten", given(STALLED.key), { type: "drop" }, HOLD_IDLE, false],
  // held, rows stalled: it waits only for the rows above them
  ["held above stalled, that turn settles: read", given(STALLED.key, "held"), { type: "rows", rows: STALLED, topSeen: true }, given(STALLED.key), true],
  ["held above stalled, that turn still going: held", given(STALLED.key, "held"), { type: "rows", rows: ABOVE_STALLED, topSeen: true }, given(STALLED.key, "held"), false],
  ["held above stalled, it stalls too: all stalled, read", given(STALLED.key, "held"), { type: "stalled", rows: rows("local-1 streamed-1 local-2"), topSeen: true }, given("local-1 streamed-1 local-2"), true],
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

  // A streaming row keeps empty text (its words go to the turn's draft); the rows whose text can
  // change while unsettled are a stopped reply's, waiting for its save (review of #3166).
  it("counts a change to an unsettled row's text as progress", () => {
    const at = (content: string) => readHeldRows([...thread(10), { ...saved(11), id: "streamed-1", content }], false).progress;
    expect(at("Hel")).not.toBe(at("Hello"));
  });
});
