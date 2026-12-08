import { connectionLineKey, gotNoAnswer, registerConnectionCheck, sayUnlessOffline } from "@/lib/network/connectionLine";
import { sendStatusLine } from "@/features/chat/model/sendUpload";
import type { ConnectivityStatus } from "@/lib/network/probe";
import type { Translate } from "@/lib/i18n/translate";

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
  it("says the connection is down while nothing is sending, and nothing once it is back", () => {
    expect(sendStatusLine("idle", null, "no_internet", t)).toBe("common.no_internet");
    expect(sendStatusLine("idle", null, "api_unreachable", t)).toBe("common.api_unreachable");
    expect(sendStatusLine("idle", null, "online", t)).toBeUndefined();
  });

  it("keeps a send's own status over the connection's", () => {
    expect(sendStatusLine("locating", null, "no_internet", t)).toBe("chat.locating");
    expect(sendStatusLine("uploading", { progress: null, cancel: () => {} }, "no_internet", t)).toBe("chat.uploading");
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
