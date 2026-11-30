import { factDisplayText, stripMemoryAsOf } from "@/features/memory/model/memoryFacts";

describe("memoryFacts", () => {
  it("drops the server's freshness stamp from a fact", () => {
    expect(stripMemoryAsOf("As of 2026-09-20: Likes short answers")).toBe("Likes short answers");
    expect(stripMemoryAsOf("  Likes tea ")).toBe("Likes tea");
  });

  it.each([
    // A line written about "User" for the model reads as a note.
    ["User prefers brief replies", "Prefers brief replies"],
    ["User's car is a 2019 Civic", "Your car is a 2019 Civic"],
    // A plain line stays as it is.
    ["Recall uses FastAPI", "Recall uses FastAPI"],
    // The server's freshness stamp is not part of the fact.
    ["As of 2026-01-01: User prefers brief replies", "Prefers brief replies"],
    ["As of 2026-01-01: Recall uses FastAPI", "Recall uses FastAPI"],
    // A lesson's progress line shows its first part, not the notes for the model.
    [
      'Learning X: reached Lesson 2, Limits (chat "Calculus"). Covered: limits, continuity',
      "Learning X: reached Lesson 2, Limits",
    ],
    // An untitled chat's lesson line has no chat note: it is cut at its covered list.
    ["Learning Python: reached Lesson 1, Variables. Covered: Variables", "Learning Python: reached Lesson 1, Variables"],
    // "User" as one of two subjects reads as "You".
    ["User and Sam are dating", "You and Sam are dating"],
    ["User or their partner picks the films", "You or their partner picks the films"],
    ["User with two friends runs a book club", "You with two friends runs a book club"],
    ["User & Sam share a flat", "You & Sam share a flat"],
  ])("shows %j as %j", (text, shown) => {
    expect(factDisplayText(text)).toBe(shown);
  });
});
