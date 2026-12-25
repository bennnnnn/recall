import { chatsApi } from "@/features/chat/api";
import { request, requestRevalidated } from "@/lib/api/client";
import { ApiRequestError } from "@/lib/api/errorBody";

jest.mock("@/lib/api/client", () => ({ request: jest.fn(), requestRevalidated: jest.fn() }));
let mockZone = "Asia/Kathmandu";
jest.mock("@/lib/datetime/deviceTimezone", () => ({ getDeviceTimezone: () => mockZone }));
beforeEach(() => {
  jest.resetAllMocks();
  mockZone = "Asia/Kathmandu";
});

// The server groups the drawer's days in the phone's zone, the one the phone files its own
// inserts in, not the profile's copy, which lags a flight (apps/api test_chat_list_zone.py).
it("reads the drawer's list in the phone's zone", async () => {
  await chatsApi.listChats("token");
  expect(requestRevalidated).toHaveBeenCalledWith("/chats?client_timezone=Asia%2FKathmandu", "token");
});

it("reads the older pages in the same zone, so they join the same headings", async () => {
  await chatsApi.listOlderChats("token", "2026-10-24T18:20:00+00:00|a b");
  expect(request).toHaveBeenCalledWith(
    "/chats?cursor=2026-10-24T18%3A20%3A00%2B00%3A00%7Ca+b&client_timezone=Asia%2FKathmandu",
    "token",
  );
});

it("reads a new zone at a new path: a list kept for the old one is never revalidated for it", async () => {
  await chatsApi.listChats("token");
  mockZone = "Pacific/Kiritimati";
  await chatsApi.listChats("token");
  const paths = jest.mocked(requestRevalidated).mock.calls.map(([path]) => path);
  expect(paths).toEqual(["/chats?client_timezone=Asia%2FKathmandu", "/chats?client_timezone=Pacific%2FKiritimati"]);
});

it("reads a calendar month in the phone's zone, as it is at each read", async () => {
  await chatsApi.chatCalendar("token", "2026-10");
  mockZone = "Europe/Paris";
  await chatsApi.chatCalendar("token", "2026-10");
  expect(jest.mocked(request).mock.calls.map(([path]) => path)).toEqual([
    "/chats/calendar?month=2026-10&client_timezone=Asia%2FKathmandu",
    "/chats/calendar?month=2026-10&client_timezone=Europe%2FParis",
  ]);
});

it("says the user's Stop for the stream it names, with how much the phone drew", async () => {
  await chatsApi.stopChatStream("token", "chat-1", "stream-1", 12);
  await chatsApi.stopChatStream("token", "chat-1", "stream-2");
  const bodies = jest.mocked(request).mock.calls.map(([path, , init]) => [path, JSON.parse(String(init?.body))]);
  expect(bodies).toEqual([
    ["/chats/chat-1/stream/stop", { stream_id: "stream-1", shown_chars: 12 }],
    ["/chats/chat-1/stream/stop", { stream_id: "stream-2" }],
  ]);
});

// A thumbs down's reasons and note go only when they say something: a plain down keeps what
// the reply already has on the server.
it("sends a rating's reasons and note only when there are some", async () => {
  await chatsApi.setMessageFeedback("token", "c", "m", "down", { reasons: ["wrong", "unsafe"], note: " Made up " });
  await chatsApi.setMessageFeedback("token", "c", "m", "down", { reasons: [], note: "Slow" });
  await chatsApi.setMessageFeedback("token", "c", "m", "down", { reasons: [], note: "  " });
  await chatsApi.setMessageFeedback("token", "c", "m", null);
  const bodies = jest.mocked(request).mock.calls.map(([, , init]) => JSON.parse(String(init?.body)));
  expect(bodies).toEqual([
    { feedback: "down", reasons: ["wrong", "unsafe"], note: "Made up" },
    { feedback: "down", note: "Slow" },
    { feedback: "down" },
    { feedback: null },
  ]);
});

describe("listAllMessages", () => {
  const msg = (id: string) => ({ id, role: "user", content: id });
  const staleCursor = () =>
    new ApiRequestError(422, JSON.stringify({ detail: { code: "invalid_cursor", message: "gone" } }));

  it("starts again from the newest page when a regenerate removed the page's anchor", async () => {
    jest
      .mocked(requestRevalidated)
      .mockResolvedValueOnce({ messages: [msg("c"), msg("d")], has_more: true })
      .mockResolvedValueOnce({ messages: [msg("c"), msg("e")], has_more: true });
    jest
      .mocked(request)
      .mockRejectedValueOnce(staleCursor())
      .mockResolvedValueOnce({ messages: [msg("a"), msg("b")], has_more: false });

    const all = await chatsApi.listAllMessages("token", "chat-1");

    expect(all.map((m) => m.id)).toEqual(["a", "b", "c", "e"]);
  });

  it("stops with the messages it has once regenerates keep moving the anchor", async () => {
    jest.mocked(requestRevalidated).mockResolvedValue({ messages: [msg("c"), msg("d")], has_more: true });
    jest.mocked(request).mockRejectedValue(staleCursor());

    const all = await chatsApi.listAllMessages("token", "chat-1");

    expect(all.map((m) => m.id)).toEqual(["c", "d"]);
    expect(request).toHaveBeenCalledTimes(3);
  });

  it("still fails on any other error", async () => {
    jest.mocked(requestRevalidated).mockResolvedValue({ messages: [msg("c")], has_more: true });
    jest.mocked(request).mockRejectedValue(new Error("offline"));

    await expect(chatsApi.listAllMessages("token", "chat-1")).rejects.toThrow("offline");
  });
});
