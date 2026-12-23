import { enteredCode } from "@/features/auth/model/codeEntry";

describe("enteredCode", () => {
  it("accepts a full replacement paste ending at the old field length", () => {
    expect(enteredCode("111111", "12345611111", { start: 6, end: 6 })).toBe("123456");
  });

  it("does not submit a truncated paste over a partial code", () => {
    expect(enteredCode("1234", "1234567", { start: 4, end: 4 })).toBe("1234");
  });
  it("takes a code pasted over selected digits when the new cursor arrives first", () => {
    expect(enteredCode("123", "1042817", { start: 7, end: 7 })).toBe("042817");
  });

  it("uses the native post-paste cursor for supplementary digits", () => {
    expect(enteredCode("0", "0𝟘𝟜𝟚𝟠𝟙𝟟", { start: 13, end: 13 })).toBe("042817");
  });

  it("keeps the digits typed, at most six", () => {
    expect(enteredCode("04281", "042817", { start: 5, end: 5 })).toBe("042817");
    expect(enteredCode("042817", "0428179", { start: 6, end: 6 })).toBe("042817");
    expect(enteredCode("", " 042 817", { start: 0, end: 0 })).toBe("042817");
  });

  // A pad typing the locale's digits had every key stripped (review of #3199).
  it.each([
    ["Devanagari", "०४२८१७"],
    ["Arabic-Indic", "٠٤٢٨١٧"],
    ["full-width", "０４２８１７"],
    ["Bengali", "০৪২৮১৭"],
  ])("reads %s digits as the code", (_script, typed) => {
    expect(enteredCode("", typed, { start: 0, end: 0 })).toBe("042817");
    expect(enteredCode("04281", `04281${typed.slice(-1)}`, { start: 5, end: 5 })).toBe("042817");
  });

  it("does not submit a short replacement when the new cursor arrives first", () => {
    expect(enteredCode("042817", "0428199", { start: 7, end: 7 })).toBe("042817");
    expect(enteredCode("042817", "04281  9  9", { start: 11, end: 11 })).toBe("042817");
    expect(enteredCode("042817", "04281999", { start: 8, end: 8 })).toBe("042817");
    expect(enteredCode("042817", "0428199", { start: 5, end: 6 })).toBe("042817");
  });

  it("keeps a full code when a digit is typed into it", () => {
    expect(enteredCode("042817", "0428179", { start: 7, end: 7 })).toBe("042817");
    expect(enteredCode("042817", "0452817", { start: 2, end: 2 })).toBe("042817");
    expect(enteredCode("042817", "0452817", { start: 3, end: 3 })).toBe("042817");
  });

  // "0" typed, then "042817" pasted, was sent as "004281" (review of #3199).
  it.each([
    ["after the typed digit, cursor before the paste", "0", "0042817", { start: 1, end: 1 }],
    ["after the typed digit, cursor after the paste", "0", "0042817", { start: 7, end: 7 }],
    ["before the typed digit, cursor before the paste", "7", "0428177", { start: 0, end: 0 }],
    ["before the typed digit, cursor after the paste", "7", "0428177", { start: 6, end: 6 }],
    ["between typed digits", "12", "1042 8172", { start: 1, end: 1 }],
    ["over a selection", "123", "1042817", { start: 1, end: 3 }],
    // A full field (kept after a refusal) with a code pasted before it, the new cursor
    // reported first: the old digits were read as the paste (review of #3199).
    ["before a full field, cursor after the paste", "111111", "042817111111", { start: 6, end: 6 }],
    ["before a full field, cursor before the paste", "111111", "042817111111", { start: 0, end: 0 }],
    ["after a full field, cursor after the paste", "111111", "111111042817", { start: 12, end: 12 }],
    ["over a selection, a selection event that matches neither", "123", "1042817", { start: 2, end: 2 }],
    ["before a full field, a cursor event that matches neither", "111111", "042817111111", { start: 12, end: 12 }],
  ])("takes a full code pasted %s", (_name, before, text, selection) => {
    expect(enteredCode(before, text, selection)).toBe("042817");
  });
});
