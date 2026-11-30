import type { TFunction } from "i18next";

import {
  documentTitle,
  groupDocuments,
  parseMemoryDate,
} from "@/features/memory/model/memoryDocuments";
import type { MemoryDocument } from "@/features/memory/types";

const WORDS: Record<string, string> = {
  "memory.doc.profile.title": "Profil",
  "memory.doc.preferences.title": "Vorlieben",
  "memory.doc.tech-stack.title": "Tech-Stack",
  "memory.doc.interests.title": "Interessen",
};
const t = ((key: string) => WORDS[key] ?? key) as unknown as TFunction;

function doc(key: string, group: MemoryDocument["group"], title = key): MemoryDocument {
  return { key, group, title, summary: `${title} summary`, updated_at: null, facts: [] };
}

describe("memory documents", () => {
  it("shows the app's words for standard pages", () => {
    expect(documentTitle(doc("profile", "you", "Profile"), t)).toBe("Profil");
  });

  it("groups You and Topics and sorts each by the shown title, Other last", () => {
    const sections = groupDocuments(
      [
        doc("notes", "topics"),
        doc("tech-stack", "topics"),
        doc("profile", "you"),
        doc("interests", "topics"),
        doc("preferences", "you"),
      ],
      t,
      "fr",
    );
    expect(sections.map((section) => [section.group, section.documents.map((d) => d.key)])).toEqual([
      ["you", ["profile", "preferences"]],
      ["topics", ["interests", "tech-stack", "notes"]],
    ]);
  });

  it("leaves out empty groups", () => {
    expect(groupDocuments([doc("profile", "you")], t).map((section) => section.group)).toEqual([
      "you",
    ]);
  });

  it("reads server dates and ignores bad ones", () => {
    expect(parseMemoryDate("2026-09-20T10:00:00Z")?.toISOString()).toBe("2026-09-20T10:00:00.000Z");
    expect(parseMemoryDate("not a date")).toBeNull();
    expect(parseMemoryDate(null)).toBeNull();
  });
});
