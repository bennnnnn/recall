import { clockFenceZone } from "@/lib/datetime/clockTime";
import { extractClockTimezone } from "@/lib/datetime/timeQuestion";

describe("clockFenceZone", () => {
  it("reads an IANA zone the engine knows from the fence's first line", () => {
    expect(clockFenceZone("America/New_York")).toBe("America/New_York");
    expect(clockFenceZone("  Europe/Paris \n")).toBe("Europe/Paris");
    expect(clockFenceZone("Etc/GMT+5")).toBe("Etc/GMT+5");
  });

  it("is the user's own zone for anything else", () => {
    expect(clockFenceZone("")).toBeUndefined();
    expect(clockFenceZone("10:30")).toBeUndefined();
    expect(clockFenceZone("TCP/IP")).toBeUndefined();
    expect(clockFenceZone("Asia/Nowhere_Town")).toBeUndefined();
  });

  it("agrees with the gate that shows the clock card", () => {
    // A legacy link the engine knows but the time-answer gate never accepts: no card asked for it.
    expect(extractClockTimezone("```clock\nUS/Eastern\n```")).toBe("");
    expect(clockFenceZone("US/Eastern")).toBeUndefined();
    const reply = "```clock\nAsia/Tokyo\n```";
    expect(clockFenceZone(extractClockTimezone(reply))).toBe("Asia/Tokyo");
  });
});
