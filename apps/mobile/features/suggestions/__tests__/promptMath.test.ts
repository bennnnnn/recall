import similarLines from "../../../../../docs/fixtures/similar_question_lines.json";

import { suggestionToSend, wrapSuggestionMath } from "@/features/suggestions/model/promptMath";

describe("wrapSuggestionMath", () => {
  it("wraps a bare caret equation and leaves the surrounding question", () => {
    expect(
      wrapSuggestionMath(
        "Why does the equation X^2 = 9 have two solutions, +3 and -3, instead of just one?",
      ),
    ).toBe(
      "Why does the equation $X^2 = 9$ have two solutions, +3 and -3, instead of just one?",
    );
  });

  it("wraps each equation in one question", () => {
    expect(
      wrapSuggestionMath(
        "What would the solutions be if the equation was X^2 = 16 instead of X^2 = 9?",
      ),
    ).toBe(
      "What would the solutions be if the equation was $X^2 = 16$ instead of $X^2 = 9$?",
    );
  });

  it("keeps an addition on the same expression", () => {
    expect(
      wrapSuggestionMath("How would you solve the equation X^2 + 4 = 13 using similar steps?"),
    ).toBe("How would you solve the equation $X^2 + 4 = 13$ using similar steps?");
  });

  it("does not wrap a question that is already delimited", () => {
    const ready = "Why does $x^2 = 9$ have two solutions?";
    expect(wrapSuggestionMath(ready)).toBe(ready);
  });

  it("leaves a question with no equation unchanged", () => {
    const plain = "Why does photosynthesis need light?";
    expect(wrapSuggestionMath(plain)).toBe(plain);
  });
});

describe("suggestionToSend", () => {
  it("spaces a tight equation so the letter and the number stay apart", () => {
    expect(suggestionToSend("Why does $x=5$ give a different value?")).toBe(
      "Why does $x = 5$ give a different value?",
    );
  });

  it("sends a fraction when the follow-up lost the f of frac", () => {
    expect(suggestionToSend(String.raw`What is $rac{\sqrt{8}}{2}$ simplified?`)).toBe(
      String.raw`What is $\frac{\sqrt{8}}{2}$ simplified?`,
    );
  });

  // The server keeps these for "3+4" (related_questions._prepare_question); all three show.
  it("keeps a short follow-up that names its numbers", () => {
    expect(suggestionToSend("What is 3 + 5?")).toBe("What is 3 + 5?");
    expect(suggestionToSend("Why does 3 + 4 equal 7?")).toBe("Why does 3 + 4 equal 7?");
    expect(suggestionToSend("Why 3?")).toBeNull();
  });

  it("counts a word once with its vowel signs", () => {
    for (const line of ["इसका उत्तर क्या है?", "यह कैसे काम करता है?", "मैं इसे कैसे सीख सकता हूँ?", "এটা কীভাবে কাজ করে?"]) {
      expect(suggestionToSend(line)).toBe(line);
    }
    expect(suggestionToSend("यह क्या है?")).toBeNull();
  });

  it("drops a fragment and a number glued to a letter or a radical", () => {
    expect(suggestionToSend("How")).toBeNull();
    expect(suggestionToSend("Education level")).toBeNull();
    expect(suggestionToSend("What is the value of $x5$ here?")).toBeNull();
    expect(suggestionToSend(String.raw`Why does $^5\sqrt{x} = 0^5$ equal zero?`)).toBeNull();
  });

  // Round 2 (2026-12-06): "$150 instead of $100" was paired as one maths span and closed up.
  it("keeps a sum of money as words", () => {
    for (const chip of [
      "What if the monthly payment was $150 instead of $100?",
      "What if the balance was $600 instead of $1200?",
      "How much total interest is paid with $100 payments?",
    ]) {
      expect(suggestionToSend(chip)).toBe(chip);
      expect(wrapSuggestionMath(chip)).toBe(chip);
    }
  });

  it("still reads maths beside a sum of money", () => {
    expect(suggestionToSend("Is $5 a lot for $x=2$ apples?")).toBe(
      "Is $5 a lot for $x = 2$ apples?",
    );
  });
});

describe("suggestionToSend takes similar questions of every kind", () => {
  it.each([
    "Solve x² = x + 1",
    "Solve $x^2 = 9$",
    "Find the derivative of sin x",
    "Effective ways of reading",
    "What is 3 + 5?",
  ])("offers %s", (line) => {
    expect(suggestionToSend(line)).not.toBeNull();
  });

  it.each(["How", "Education level", "3 + 5", ""])("offers no fragment: %p", (line) => {
    expect(suggestionToSend(line)).toBeNull();
  });
});

// The server keeps a line by the same file, so none it sends is dropped here.
it.each(similarLines)("agrees with the server on $line", ({ line, kept }) => {
  expect(suggestionToSend(line) !== null).toBe(kept);
});
