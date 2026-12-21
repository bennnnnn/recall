import { addRecent, setRecent } from "@/lib/cache/recentEntries";

describe("recentEntries", () => {
  it("setRecent keeps the newest entries, a rewritten key counting as new", () => {
    const map = new Map<string, number>();
    setRecent(map, "a", 1, 2);
    setRecent(map, "b", 2, 2);
    setRecent(map, "a", 3, 2);
    setRecent(map, "c", 4, 2);
    expect([...map]).toEqual([["a", 3], ["c", 4]]);
  });

  it("addRecent keeps the newest keys, an added key counting as new", () => {
    const set = new Set<string>();
    for (const key of ["a", "b", "c", "a", "d"]) addRecent(set, key, 3);
    expect([...set]).toEqual(["c", "a", "d"]);
  });

  it("keeps everything up to the bound", () => {
    const set = new Set<number>();
    for (let key = 0; key < 3; key += 1) addRecent(set, key, 3);
    expect(set.size).toBe(3);
  });
});
