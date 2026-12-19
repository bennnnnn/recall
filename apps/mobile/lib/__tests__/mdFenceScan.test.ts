import {
  closesFence,
  dropFences,
  mapClosedFences,
  readFenceMarker,
  readFenceMarkerLoose,
  replaceFirstClosedFenceBody,
  collectClosedFenceBodies,
  mentionsWord,
  parseFenceLang,
  scanFences,
  stripLangFence,
} from "@/lib/fence/scan";

describe("parseFenceLang", () => {
  it("lowercases and strips trailing fence metadata", () => {
    expect(parseFenceLang("TypeScript")).toBe("typescript");
    expect(parseFenceLang("js {highlight}")).toBe("js");
    expect(parseFenceLang("math{x}")).toBe("math");
    expect(parseFenceLang("python:run")).toBe("python");
    expect(parseFenceLang("  ")).toBe("");
  });
});

describe("replaceFirstClosedFenceBody", () => {
  it("rewrites the first closed fence and keeps surrounding prose", () => {
    const text = "Intro\n```email\nTo: a@b.com\nSubject: Hi\n\nHello\n```\nOutro\n";
    const next = replaceFirstClosedFenceBody(
      text,
      "email",
      "To: b@c.com\nSubject: Bye\n\nShorter",
    );
    expect(next).toBe(
      "Intro\n```email\nTo: b@c.com\nSubject: Bye\n\nShorter\n```\nOutro\n",
    );
  });

  it("returns null when the language fence is missing", () => {
    expect(replaceFirstClosedFenceBody("plain", "email", "Hi")).toBeNull();
  });
});

describe("mapClosedFences", () => {
  it("does not treat a following ```math opener as the previous fence's closer", () => {
    const text = ["```math", "a", "```math", "b"].join("\n");
    const seen: string[] = [];
    const out = mapClosedFences(text, (_info, body, original) => {
      seen.push(body.trim());
      return original;
    });
    expect(seen).toEqual([]);
    expect(out).toContain("```math\na");
    expect(out).toContain("```math\nb");
  });

  it("finds the same fences as searching from every opener did", () => {
    // The walk before it skipped openers it knew had no closer: every opener searched on.
    const searchEveryOpener = (text: string) => {
      const lines = text.split("\n");
      const out: string[] = [];
      for (let i = 0; i < lines.length; ) {
        const marker = readFenceMarker(lines[i]!);
        let end = -1;
        if (marker && !marker.info.includes("|")) {
          for (let j = i + 1; j < lines.length && end < 0; j += 1) {
            const inner = readFenceMarker(lines[j]!);
            if (inner && closesFence(inner, marker)) end = j;
          }
        }
        if (end < 0) {
          out.push(lines[i]!);
          i += 1;
        } else {
          out.push(`<${marker!.info}|${lines.slice(i + 1, end).join("\n")}>`);
          i = end + 1;
        }
      }
      return out.join("\n");
    };
    const pieces = ["```", "````", "```js", "````py", "~~~", "~~~~", "~~~ts", "``` | ```java", "text", "", "  ```", "`````"];
    let seed = 7;
    const next = () => {
      // 32-bit arithmetic: a float product past 2^53 lost its low bits and drew only a
      // few of the pieces.
      seed = (Math.imul(seed, 1_103_515_245) + 12_345) >>> 0;
      return seed;
    };
    for (let round = 0; round < 2_000; round += 1) {
      const text = Array.from({ length: 1 + (next() % 14) }, () => pieces[next() % pieces.length]).join("\n");
      const marked = mapClosedFences(text, (info, body) => `<${info}|${body}>`);
      expect(marked).toBe(searchEveryOpener(text));
    }
  });
});

describe("readFenceMarkerLoose", () => {
  it("sees a 4-space-indented ```math that readFenceMarker rejects", () => {
    const line = "    ```math";
    expect(readFenceMarker(line)).toBeNull();
    expect(readFenceMarkerLoose(line)).toEqual({
      char: "`",
      len: 3,
      info: "math",
    });
  });
});

describe("scanFences", () => {
  it("reads each fence with its info, body and range", () => {
    const text = "Intro\n```smiles\nCCO\n```\nOutro";
    const [fence] = scanFences(text);
    expect(fence).toMatchObject({ info: "smiles", body: "CCO", closed: true });
    expect(text.slice(fence!.start, fence!.end)).toBe("```smiles\nCCO\n```");
  });

  it("finds several fences in order", () => {
    const fences = scanFences("```a\n1\n```\n\n```b\n2\n```");
    expect(fences.map((fence) => [fence.info, fence.body])).toEqual([
      ["a", "1"],
      ["b", "2"],
    ]);
  });

  it("keeps a shorter fence inside a longer one as body", () => {
    const fences = scanFences("````md\n```js\nx\n```\n````");
    expect(fences).toHaveLength(1);
    expect(fences[0]!.body).toBe("```js\nx\n```");
  });

  it("reads tilde fences and does not close one with backticks", () => {
    const fences = scanFences("~~~text\n```\nnot a closer\n~~~");
    expect(fences).toHaveLength(1);
    expect(fences[0]!.closed).toBe(true);
    expect(fences[0]!.body).toBe("```\nnot a closer");
  });

  it("runs an unclosed fence to the end, as a streaming reply looks", () => {
    const text = "Hi\n```smiles\nCC";
    const [fence] = scanFences(text);
    expect(fence).toMatchObject({ info: "smiles", body: "CC", closed: false });
    expect(fence!.end).toBe(text.length);
  });

  it("does not take a closer line with an info string for a closer", () => {
    const fences = scanFences("```a\nx\n```b\ny\n```");
    expect(fences).toHaveLength(1);
    expect(fences[0]!.body).toBe("x\n```b\ny");
  });

  it("finds nothing in prose", () => {
    expect(scanFences("no fences here\n\nat all")).toEqual([]);
    expect(scanFences("")).toEqual([]);
  });
});

describe("stripLangFence", () => {
  it("drops every closed fence of the language with its closer's line break", () => {
    expect(stripLangFence("A\n```reminder\n{}\n```\nB\n```reminder\n{}\n```\n", "reminder")).toBe("A\nB\n");
  });

  it("drops a last fence of the language still streaming", () => {
    expect(stripLangFence('A\n```reminder\n{}\n```\nB\n```reminder\n{"ti', "reminder")).toBe("A\nB\n");
  });

  it("keeps other languages, open or closed, and reads the language in any case", () => {
    expect(stripLangFence("A\n```Reminder\n{}\n```\n```reminder_proposal\n{}\n```\n", "reminder")).toBe(
      "A\n```reminder_proposal\n{}\n```\n",
    );
    expect(stripLangFence("A\n```python\nx = 1\n", "reminder")).toBe("A\n```python\nx = 1\n");
  });

  it("leaves a fence shown inside another block alone", () => {
    const text = "~~~text\n```reminder\n{}\n```\n~~~\n";
    expect(stripLangFence(text, "reminder")).toBe(text);
  });
});

describe("dropFences", () => {
  it("reads the rest of the text as before once a fence is dropped", () => {
    const text = "```a\nx\n```\n```b\ny\n```\nend";
    expect(dropFences(text, (span) => span.info === "a")).toBe("```b\ny\n```\nend");
    expect(dropFences(text, () => false)).toBe(text);
  });
});

describe("reading a text's fences again (audit MX-4)", () => {
  it("gives the same spans for the same text, each read its own list", () => {
    const text = "Intro\n```js\nx\n```\n~~~\nopen";
    const first = scanFences(text);
    const kept = [...first];
    const again = scanFences(`${text}`);
    expect(again).toEqual(kept);
    expect(again).not.toBe(first);
    again.pop();
    first.pop();
    expect(scanFences(text)).toEqual(kept);
    expect(scanFences(text)).toHaveLength(2);
    expect(Object.isFrozen(kept[0])).toBe(true);
    expect(scanFences(text, true)).toEqual(kept);
  });

  it("reads a text's fences once, and not at all for a language it never names", () => {
    const text = "Intro\n```js\nx\n```\n";
    const span = scanFences(text)[0];
    expect(scanFences(text)[0]).toBe(span);
    // Three texts that never name "sources": skipped, so the memo still holds `text`.
    for (const other of ["a\n```js\n1\n```", "b\n```js\n2\n```", "c\n```js\n3\n```"]) {
      expect(collectClosedFenceBodies(other, "sources")).toEqual([]);
    }
    expect(scanFences(text)[0]).toBe(span);
  });

  it("keeps a strict read and a loose read of one text apart", () => {
    const text = "- step\n    ```html\n    <p>x</p>\n    ```";
    expect(scanFences(text)).toHaveLength(0);
    expect(scanFences(text, true)).toHaveLength(1);
    expect(scanFences(text)).toHaveLength(0);
  });

  it("finds a fence's language in any case before it scans", () => {
    expect(mentionsWord("```SOURCES\n[]\n```", "sources")).toBe(true);
    expect(mentionsWord("```cloc\u212A\n12:00\n```", "clock")).toBe(true);
    expect(mentionsWord("no fence here", "sources")).toBe(false);
    expect(collectClosedFenceBodies("```Sources\n[1]\n```", "sources")).toEqual(["[1]\n"]);
    expect(stripLangFence("a\n```Reminder\nx\n```\nb", "reminder")).toBe("a\nb");
  });
});
