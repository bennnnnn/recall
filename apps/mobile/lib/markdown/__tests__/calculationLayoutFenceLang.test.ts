import { layoutCalculations } from "@/lib/markdown/calculationLayout";

describe("calculation layout reads a fence's language as every reader does", () => {
  const body = "x = 1 + 1 = 2\n```";

  it("splits a ```math fence's chain", () => {
    const text = `\`\`\`math\n${body}`;
    expect(layoutCalculations(text)).not.toBe(text);
  });

  // Before parseFenceLang owned this, ```math{x} read as the language `math{x}` here alone.
  it.each(["math{x}", "math:display", "MATH [1]"])("reads ```%s as a math fence", (info) => {
    const plain = layoutCalculations(`\`\`\`math\n${body}`);
    expect(layoutCalculations(`\`\`\`${info}\n${body}`)).toBe(plain.replace("```math", `\`\`\`${info}`));
  });

  it("leaves a code fence alone", () => {
    const text = `\`\`\`python\n${body}`;
    expect(layoutCalculations(text)).toBe(text);
  });
});
