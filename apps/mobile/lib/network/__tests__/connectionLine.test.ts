import { connectionLineKey, gotNoAnswer, noAnswerKey, registerConnectionCheck, sayUnlessOffline } from "@/lib/network/connectionLine";
import { sendStatusLine } from "@/features/chat/model/sendUpload";
import type { ConnectivityStatus } from "@/lib/network/probe";
import type { Translate } from "@/lib/i18n/translate";
import { reportFailure } from "@/lib/sentry";

jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));

const t = ((key: string) => key) as Translate;

describe("connectionLineKey", () => {
  it.each<[ConnectivityStatus, string | undefined]>([
    ["online", undefined],
    ["no_internet", "common.no_internet"],
    ["api_unreachable", "common.api_unreachable"],
  ])("%s → %s", (status, key) => {
    expect(connectionLineKey(status)).toBe(key);
  });
});

describe("the composer's status line", () => {
  it("says only a send's own status, never the connection (the chat's body does)", () => {
    expect(sendStatusLine("idle", null, t)).toBeUndefined();
    expect(sendStatusLine("locating", null, t)).toBe("chat.locating");
    expect(sendStatusLine("uploading", { progress: null, cancel: () => {} }, t)).toBe("chat.uploading");
  });
});

describe("sayUnlessOffline", () => {
  const unreachable = new TypeError("Network request failed");
  let release: () => void = () => {};
  afterEach(() => release());
  const flush = async () => {
    await Promise.resolve();
    await Promise.resolve();
  };

  it("says any other failure at once, with no check", () => {
    const say = jest.fn();
    const recheck = jest.fn<Promise<ConnectivityStatus>, []>();
    release = registerConnectionCheck(recheck);
    sayUnlessOffline(Object.assign(new Error("refused"), { status: 500 }), say);
    expect(say).toHaveBeenCalledTimes(1);
    expect(recheck).not.toHaveBeenCalled();
  });

  it("says nothing when the check finds the connection down: the screen's line says it", async () => {
    const say = jest.fn();
    release = registerConnectionCheck(() => Promise.resolve("no_internet"));
    sayUnlessOffline(unreachable, say);
    await flush();
    expect(say).not.toHaveBeenCalled();
  });

  it("says the failure when the check finds the connection up, or fails itself", async () => {
    const say = jest.fn();
    release = registerConnectionCheck(() => Promise.resolve("online"));
    sayUnlessOffline(unreachable, say);
    await flush();
    expect(say).toHaveBeenCalledTimes(1);
    release();
    release = registerConnectionCheck(() => Promise.reject(new Error("probe")));
    sayUnlessOffline(unreachable, say);
    await flush();
    expect(say).toHaveBeenCalledTimes(2);
  });

  it("says the failure at once with no check mounted", () => {
    const say = jest.fn();
    sayUnlessOffline(unreachable, say);
    expect(say).toHaveBeenCalledTimes(1);
  });
});

// The client counts a gateway's 502–504 as a connection failure: so does the rule.
it.each([
  [new TypeError("Network request failed"), true],
  [Object.assign(new Error("Bad gateway"), { status: 502 }), true],
  [Object.assign(new Error("Unavailable"), { status: 503 }), true],
  [Object.assign(new Error("Timeout"), { status: 504 }), true],
  [Object.assign(new Error("Server error"), { status: 500 }), false],
  [Object.assign(new Error("Not found"), { status: 404 }), false],
])("gotNoAnswer(%s) is %s", (error, expected) => {
  expect(gotNoAnswer(error)).toBe(expected);
});

// #3145 review: a Library or Memory action with no answer said "Couldn't reach Raylem" on a
// phone with no internet at all. The connection is checked first.
describe("noAnswerKey", () => {
  let release: () => void = () => {};
  afterEach(() => release());

  it.each<[ConnectivityStatus, string]>([
    ["no_internet", "common.offline_try_again"],
    ["api_unreachable", "common.unreachable"],
    ["online", "common.unreachable"],
  ])("a check that finds %s says %s", async (status, key) => {
    release = registerConnectionCheck(() => Promise.resolve(status));
    await expect(noAnswerKey()).resolves.toBe(key);
  });

  it("says Raylem did not answer with no check mounted, or one that fails, which Sentry hears of", async () => {
    await expect(noAnswerKey()).resolves.toBe("common.unreachable");
    expect(reportFailure).not.toHaveBeenCalled();
    const thrown = new Error("probe");
    release = registerConnectionCheck(() => Promise.reject(thrown));
    await expect(noAnswerKey()).resolves.toBe("common.unreachable");
    expect(reportFailure).toHaveBeenCalledWith("connection_check", thrown);
  });
});
