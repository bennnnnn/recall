import { nameLines } from "@/lib/markdown/nameLines";

const URL = "https://www.google.com/maps/search/?api=1&query=OPA";

describe("nameLines", () => {
  it.each([
    ["a bold link, a dash", `1. **[OPA!](${URL})** - Greek fare.`, `1. **[OPA!](${URL})**\n\n   Greek fare.`],
    ["an en dash", `1. **[OPA!](${URL})** – Greek fare.`, `1. **[OPA!](${URL})**\n\n   Greek fare.`],
    ["a colon in the bold", `- **[OPA!](${URL}):** Greek fare.`, `- **[OPA!](${URL}):**\n\n  Greek fare.`],
    ["bold inside the link", `2. [**OPA!**](${URL}) — Greek fare.`, `2. [**OPA!**](${URL})\n\n   Greek fare.`],
    ["a streaming name's mark", `1. **[OPA!](check "Avon")** - Greek fare.`, `1. **[OPA!](check "Avon")**\n\n   Greek fare.`],
    ["a paragraph, no list", `**[OPA!](${URL})** - Greek fare.`, `**[OPA!](${URL})**\n\nGreek fare.`],
  ])("puts the name on its own line: %s", (_what, input, output) => {
    expect(nameLines(input)).toBe(output);
  });

  it.each([
    ["a bold name with no link", "1. **OPA!** - Greek fare."],
    ["a link inside a sentence", `Try [OPA!](${URL}) - it is good.`],
    ["a name with nothing after it", `1. **[OPA!](${URL})**`],
    ["a name with no separator", `1. **[OPA!](${URL})** has Greek fare.`],
  ])("leaves %s as it is", (_what, input) => {
    expect(nameLines(input)).toBe(input);
  });

  it("leaves code alone", () => {
    const code = "```\n1. **[OPA!](x)** - y\n```";
    expect(nameLines(code)).toBe(code);
  });
});
