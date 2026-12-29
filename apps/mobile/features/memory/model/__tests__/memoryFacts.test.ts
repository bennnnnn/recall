import { factDisplayText, savedFactText, stripMemoryAsOf } from "@/features/memory/model/memoryFacts";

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

  const LESSON = 'Learning X: reached Lesson 2, Limits (chat "Calculus"). Covered: limits';
  it.each([
    // The page's words, unchanged: the saved line, whatever it hides.
    ["As of 2026-01-01: User speaks Amharic", "Speaks Amharic", "User speaks Amharic"],
    ["The user lives in Denver", "Lives in Denver", "The user lives in Denver"],
    [LESSON, "Learning X: reached Lesson 2, Limits", LESSON],
    // Edited: the subject goes back on.
    ["User speaks Amharic", "Speaks Amharic and English", "User speaks Amharic and English"],
    ["User speaks Amharic", " speaks French ", "User speaks French"],
    ["User's name is Bini", "Your name is Ben", "User's name is Ben"],
    ["User and Sam are dating", "You and Sam are married", "User and Sam are married"],
    ["User iPhones only", "IPhones and iPads", "User iPhones and iPads"],
    // A lesson line keeps its notes for the model while it is still one.
    [LESSON, "Learning X: reached Lesson 3", 'Learning X: reached Lesson 3 (chat "Calculus"). Covered: limits'],
    [LESSON, "Finished X", "Finished X"],
    [LESSON, "Learning French: reached Lesson 1", "Learning French: reached Lesson 1"],
    // Begun afresh, or never about "User": as typed.
    ["User has a daughter named Christy", "Christy is in college", "Christy is in college"],
    // "You" the reader typed is Raylem, not the user.
    ["User wants brief replies", "You can disagree with me more", "You can disagree with me more"],
    ["User wants brief replies", "Your replies are too long", "Your replies are too long"],
    ["User's favorite color is blue", "Your replies are too long", "Your replies are too long"],
    ["User and Sam are dating", "You can disagree with me more", "You can disagree with me more"],
    ["Recall uses FastAPI", "Recall uses FastAPI and Neon", "Recall uses FastAPI and Neon"],
    ["User speaks Amharic", "  ", ""],
  ])("saves %j edited to %j", (saved, typed, kept) => {
    expect(savedFactText(typed, saved)).toBe(kept);
  });
});
