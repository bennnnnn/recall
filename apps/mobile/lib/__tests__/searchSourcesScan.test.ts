import { dropFences } from "@/lib/fence/scan";
import { stripSearchSourcesFromContent } from "@/lib/searchSources";

jest.mock("@/lib/fence/scan", () => {
  const actual = jest.requireActual<typeof import("@/lib/fence/scan")>("@/lib/fence/scan");
  return { ...actual, dropFences: jest.fn(actual.dropFences) };
});

const scans = jest.mocked(dropFences);

beforeEach(() => scans.mockClear());

// Perf audit 2026-12-20: every streamed frame scanned the whole reply for sources fences,
// a long code reply included. A reply that can hold none is not scanned.
it("scans no reply that can hold no sources fence", () => {
  const code = `Here is the loop:\n\n\`\`\`python\n${"for i in range(10):\n    print(i)\n".repeat(400)}\`\`\``;
  expect(stripSearchSourcesFromContent(code)).toBe(code);
  expect(scans).not.toHaveBeenCalled();
});

it("still strips a sources fence, labelled or bare", () => {
  const labelled = 'Answer.\n\n```sources\n[{"title":"AP","url":"https://apnews.com/a"}]\n```';
  const bare = 'Answer.\n\n```\n[{"title":"AP","url":"https://apnews.com/a"}]\n```';
  expect(stripSearchSourcesFromContent(labelled)).toBe("Answer.");
  expect(stripSearchSourcesFromContent(bare)).toBe("Answer.");
  expect(scans).toHaveBeenCalledTimes(2);
});

// Review of #3166: tildes open a fence too.
it("strips a sources fence written with tildes, labelled or bare", () => {
  const labelled = 'Answer.\n\n~~~sources\n[{"title":"AP","url":"https://apnews.com/a"}]\n~~~';
  const bare = 'Answer.\n\n~~~\n[{"title":"AP","url":"https://apnews.com/a"}]\n~~~';
  expect(stripSearchSourcesFromContent(labelled)).toBe("Answer.");
  expect(stripSearchSourcesFromContent(bare)).toBe("Answer.");
});

it("parses no bare fence that is not a JSON array", () => {
  const parse = jest.spyOn(JSON, "parse");
  try {
    const content = 'A config:\n\n```\n{"url": "https://example.com", "title": "x"}\n```';
    expect(stripSearchSourcesFromContent(content)).toBe(content);
    expect(parse).not.toHaveBeenCalled();
  } finally {
    parse.mockRestore();
  }
});

it.each(['{"url":"https://x.test"}', '{"title":"Example"}'])("strips a bare fence with only %s", (row) => {
  const content = "Answer.\n\n~~~\n[" + row + "]\n~~~";
  expect(stripSearchSourcesFromContent(content)).toBe("Answer.");
});
