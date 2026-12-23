import { api } from "@/lib/api";

import {
  claimSeen,
  forgetTurn,
  noteVerdict,
  readTurnStatus,
  refusable,
  restoreUnderCheck,
  settledVerdict,
  turnEpoch,
} from "../turnStatusRead";

jest.mock("@/lib/api", () => ({ api: { turnStatus: jest.fn() } }));

type Session = Parameters<typeof readTurnStatus>[0];

const turnStatus = api.turnStatus as jest.Mock;
const newSession = () => ({ getToken: () => "token" }) as unknown as Session;

describe("turn ledger", () => {
  beforeEach(() => turnStatus.mockReset());

  it("does not evict a dropped claim while displaying unrelated saved turns", async () => {
    const session = newSession();
    turnStatus.mockResolvedValue({ state: "processing", messages: [] });
    await readTurnStatus(session, "token", "a", "claim", new AbortController().signal);
    for (let i = 0; i < 250; i++) restoreUnderCheck(session, "other", String(i));
    expect(claimSeen(session, "a", "claim")).toBe(true);
  });

  it("notes what a read showed for the sending it was made for", async () => {
    const session = newSession();
    turnStatus.mockResolvedValue({ state: "processing", messages: [] });
    await readTurnStatus(session, "token", "chat-1", "client-1", new AbortController().signal);
    expect(claimSeen(session, "chat-1", "client-1")).toBe(true);
    expect(refusable(session, "chat-1", "client-1")).toBe(true);
  });

  it("notes nothing from a read a Retry outran", async () => {
    const session = newSession();
    let answer: (value: unknown) => void = () => undefined;
    turnStatus.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    const read = readTurnStatus(session, "token", "chat-1", "client-1", new AbortController().signal);
    forgetTurn(session, "chat-1", "client-1");
    answer({
      state: "processing",
      messages: [{ role: "user", client_message_id: "client-1" }],
    });
    await read;
    expect(claimSeen(session, "chat-1", "client-1")).toBe(false);
    expect(refusable(session, "chat-1", "client-1")).toBe(false);
  });

  it("keeps a verdict only for the sending its check began on", () => {
    const session = newSession();
    const epoch = turnEpoch(session, "chat-1", "client-1");
    forgetTurn(session, "chat-1", "client-1");
    expect(noteVerdict(session, "chat-1", "client-1", false, epoch)).toBe(false);
    expect(settledVerdict(session, "chat-1", "client-1")).toBeUndefined();
    expect(noteVerdict(session, "chat-1", "client-1", false, turnEpoch(session, "chat-1", "client-1"))).toBe(true);
    expect(settledVerdict(session, "chat-1", "client-1")).toBe(false);
  });
});
