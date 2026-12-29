import { Fragment, memo, useContext, useMemo, useRef, type ReactElement } from "react";
import { Pressable, Text, useWindowDimensions, View } from "react-native";

import { ResettableErrorBoundary } from "@/components/ResettableErrorBoundary";
import { reportMathDraftCrash } from "@/lib/sentry";
import { InSentBubble, MathDraftSize, type MathDraftSizes } from "@/features/chat/components/mathDraftSize";
import { useDraftStyles, type DraftStyles } from "@/features/chat/components/mathDraftStyles";
import { DraftCases } from "@/features/chat/components/DraftCases";
import { DraftRadical, RADICAL_INDEX_RATIO } from "@/features/chat/components/DraftRadical";
import { MathComposerCaret } from "@/features/chat/components/MathComposerCaret";
import { MathText } from "@/components/rich/MathText";
import { splitInlineMath } from "@/lib/markdown/preprocess";
import { caretStopsBetween } from "@/lib/math/keyboard/caretStops";
import { findDraftNodes, shiftDraftNodes, type DraftNode } from "@/lib/math/keyboard/draftNodes";
import { caretAfterExpression, caretBeforeExpression } from "@/lib/math/keyboard/draftSlots";
import { cutAtOperations, DRAFT_TEXT_SIZE, draftShowsMathPreview, draftTermBefore, eachSideOf, scriptSize, spacedDraftMath, spokenDraft, splitBeforeOperator, textRuns } from "@/lib/math/keyboard/draftText";
import { healDroppedCommandSlash } from "@/lib/math/healMathSource";
import { innermostSlot, type LatexGroup } from "@/lib/math/keyboard/symbols";
import { inputHints, withInputHints, type DrawnNode } from "@/lib/math/keyboard/inputHints";
import { latexNeedsTallLine, MATH_TALL_LINE_HEIGHT } from "@/lib/math/text";
import { BODY_LINE_AT_16, SQRT_LINE_AT_16 } from "@/lib/math/layout";
import { useTheme, type Theme } from "@/lib/theme/colors";

type ScriptNode = Extract<DraftNode, { kind: "script" }>;

/** ∑, ∏, and lim carry their scripts above and below. A definite integral is drawn separately. */
const LIMIT_BASE = /\\(?:sum|prod|lim)\s*$/;

const INTEGRAL_BASE = /\\int\s*$/;
/** ∑ and ∏ are drawn upright and large, as print has them, with the maths face's
 * capitals: it has no ∑ of its own, and the phone's is a heavy sans one. `lim` is a word. */
const BIG_SIGNS: Record<string, string> = { sum: "Σ", prod: "Π" };
/** A run cut from the text before it sits against it: one number, not two. */
const JOINED = { paddingLeft: 0, marginLeft: -3 };

function isLimitBase(input: string, node: DrawnNode): boolean {
  return node.kind === "text" && LIMIT_BASE.test(input.slice(node.start, node.end).replace(/\$/g, ""));
}

function isIntegralBase(input: string, node: DrawnNode): boolean {
  return node.kind === "text" && INTEGRAL_BASE.test(input.slice(node.start, node.end).replace(/\$/g, ""));
}

/** A superscript or subscript belongs on the previous symbol, not as the next item in the row. */
function clusterDraftNodes(nodes: DrawnNode[]): { node: DrawnNode; scripts: ScriptNode[] }[] {
  const groups: { node: DrawnNode; scripts: ScriptNode[] }[] = [];
  for (let i = 0; i < nodes.length; i += 1) {
    const node = nodes[i]!;
    if (node.kind === "script") {
      const prev = groups[groups.length - 1];
      if (prev) prev.scripts.push(node);
      else groups.push({ node, scripts: [] });
      continue;
    }
    const scripts: ScriptNode[] = [];
    while (nodes[i + 1]?.kind === "script") {
      scripts.push(nodes[i + 1] as ScriptNode);
      i += 1;
    }
    groups.push({ node, scripts });
  }
  return groups;
}

/** The caret stands between two drawn pieces, with no text on either side to draw it. */
function caretBetween(pieces: ReturnType<typeof clusterDraftNodes>, i: number, caret: number): boolean {
  const last = i > 0 ? (pieces[i - 1]!.scripts.at(-1) ?? pieces[i - 1]!.node) : null;
  const { node } = pieces[i]!;
  return last != null && last.kind !== "text" && node.kind !== "text" && caret === node.start;
}

/** The composer's text field reads the draft; its caret targets are for sight. */
const READER_SKIPS = { accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" } as const;

type Props = {
  input: string;
  caret?: number;
  onMoveCaret?: (pos: number) => void;
  /** Composer only. Sent bubbles must not show an insert caret. */
  showCaret?: boolean;
  /**
   * A sent bubble sizes to its math. The composer's fixed row height left
   * empty space under one-line math such as `[4,4]`.
   */
  sent?: boolean;
  /** The formula's text size: a message's unless the math keyboard's page gives its own. */
  size?: number;
  /** The first line's least height, so a fraction typed on it does not move the line. */
  lineHeight?: number;
};

/**
 * The draft drawn as maths. A draft the drawing cannot take reads as typed: the composer and
 * the sent bubble keep the user's words, never a crashed screen.
 */
export const MathDraftPreview = memo(function MathDraftPreview(props: Props) {
  return (
    <ResettableErrorBoundary
      area="math_draft"
      resetKey={props.input}
      report={reportMathDraftCrash}
      fallback={<DraftAsTyped input={props.input} sent={props.sent ?? false} size={props.size} />}
    >
      <InSentBubble.Provider value={props.sent ?? false}>
        <DrawnDraft {...props} />
      </InSentBubble.Provider>
    </ResettableErrorBoundary>
  );
});

function DraftAsTyped({ input, sent, size = DRAFT_TEXT_SIZE }: { input: string; sent: boolean; size?: number }) {
  const theme = useTheme();
  const s = useDraftStyles(size);
  return (
    <View
      style={[s.wrap, sent && s.sent]}
      testID="math-draft-as-typed"
      // As the drawing: hidden in the composer (its text field reads the draft), spoken when sent.
      // The words as typed: none of the drawing's code, which may be what threw.
      {...(sent ? { accessible: true, accessibilityRole: "text", accessibilityLabel: input } : READER_SKIPS)}
    >
      <Text style={{ color: theme.text, fontSize: size }}>{input}</Text>
    </View>
  );
}

function DrawnDraft({
  input,
  caret = 0,
  onMoveCaret,
  showCaret = true,
  sent = false,
  size = DRAFT_TEXT_SIZE,
  lineHeight,
}: Props) {
  const s = useDraftStyles(size);
  const sizes = useMemo(() => ({ base: size, size }), [size]);
  // When the input looks like math but has no `$` delimiters (e.g. "√9" or
  // "x^2 = 4"), wrap it so findDraftNodes/splitInlineMath treat it as math.
  const healed = useMemo(() => {
    const wrapped = input.includes("$") ? input : `$${input}$`;
    return healDroppedCommandSlash(wrapped, caret, caret);
  }, [input, caret]);
  const mathInput = healed.text;
  const viewCaret = healed.start;
  const { nodes, hints } = useMemo(() => {
    const found = findDraftNodes(mathInput);
    const waiting = sent ? [] : inputHints(mathInput, found, 0, mathInput.length);
    return { nodes: withInputHints(cutAtOperations(mathInput, found), waiting), hints: waiting };
  }, [mathInput, sent]);
  const parts = useMemo(() => splitInlineMath(mathInput), [mathInput]);
  const before = caretBeforeExpression(mathInput);
  const after = caretAfterExpression(mathInput);
  const tall = parts.some((p) => p.type === "math" && latexNeedsTallLine(p.value));
  if (!draftShowsMathPreview(input)) return null;
  const liveCaret = showCaret && viewCaret >= 0;
  // An empty box where an input is still to come draws the caret that stands there.
  const inHint = hints.includes(viewCaret);
  const showBeforeCaret = liveCaret && !inHint && viewCaret <= before && viewCaret < after;
  const showAfterCaret = liveCaret && !inHint && viewCaret >= after;

  const pieces = clusterDraftNodes(nodes);
  const shownCaret = liveCaret ? viewCaret : -1;
  const pieceCaret = inHint ? -1 : shownCaret;
  return (
    <MathDraftSize.Provider value={sizes}>
    <View
      style={[s.wrap, s.row, sent ? s.sent : tall && { minHeight: MATH_TALL_LINE_HEIGHT }]}
      testID="math-draft-preview"
      {...(sent ? { accessible: true, accessibilityRole: "text", accessibilityLabel: spokenDraft(mathInput) } : READER_SKIPS)}
    >
      {/* A sent bubble has no caret: its targets wrapped to an empty second line. */}
      {sent ? null : (
        <Pressable
          testID="math-slot-before"
          onPress={() => onMoveCaret?.(before)}
          style={[s.edge, lineHeight != null && { minHeight: lineHeight }]}
          accessible={false}
        >
          {showBeforeCaret ? <MathComposerCaret testID="math-slot-before-caret" /> : null}
        </Pressable>
      )}
      {pieces.map((piece, i) => (
        <Fragment key={`${piece.node.kind}-${piece.node.start}`}>
          {caretBetween(pieces, i, pieceCaret) ? <MathComposerCaret testID="math-slot-between-caret" between /> : null}
          <DraftAtom
            piece={piece}
            input={mathInput}
            caret={piece.node.kind === "hint" ? shownCaret : pieceCaret}
            before={before}
            after={after}
            onMoveCaret={onMoveCaret}
            top
          />
        </Fragment>
      ))}
      {sent ? null : (
        <Pressable
          testID="math-slot-after"
          onPress={() => onMoveCaret?.(after)}
          style={s.edge}
          accessible={false}
        >
          {showAfterCaret ? <MathComposerCaret testID="math-slot-after-caret" /> : null}
        </Pressable>
      )}
    </View>
    </MathDraftSize.Provider>
  );
}

/**
 * The math keyboard's page before its first key: the caret where that key will be drawn, laid
 * out as the draft is, so nothing moves when it lands.
 */
export function EmptyMathDraft({ size, lineHeight }: { size: number; lineHeight: number }) {
  const s = useDraftStyles(size);
  const sizes = useMemo(() => ({ base: size, size }), [size]);
  return (
    <MathDraftSize.Provider value={sizes}>
      <View style={[s.wrap, s.row]} pointerEvents="none" testID="math-draft-empty">
        <View style={[s.edge, { minHeight: lineHeight }]} />
        <View style={s.textHit}>
          <MathComposerCaret testID="math-composer-caret" />
        </View>
      </View>
    </MathDraftSize.Provider>
  );
}

function DraftAtom({
  piece,
  input,
  caret,
  before,
  after,
  onMoveCaret,
  top = false,
}: {
  piece: { node: DrawnNode; scripts: ScriptNode[] };
  input: string;
  caret: number;
  before: number;
  after: number;
  onMoveCaret?: (pos: number) => void;
  /** A piece of the draft's own row, not inside a box: the only place a letter leans. */
  top?: boolean;
}) {
  const s = useDraftStyles();
  const limits = piece.scripts.length > 0 && isLimitBase(input, piece.node);
  const integral = piece.scripts.length > 0 && isIntegralBase(input, piece.node);
  const sup = piece.scripts.filter((node) => node.mark === "^");
  const sub = piece.scripts.filter((node) => node.mark === "_");
  const kit = { input, caret, before, after, onMoveCaret };
  // An operator's limits sit on the operator alone: the text before it stays text.
  const split = (integral || limits) && piece.node.kind === "text" ? splitBeforeOperator(input, piece.node) : null;
  const lead = split?.lead ? <DraftPiece node={split.lead} {...kit} top={top} /> : null;
  const base = <DraftPiece node={split?.operator ?? piece.node} led={lead !== null} {...kit} top={top} script={sup.length ? "sup" : sub.length ? "sub" : undefined} />;
  const operator = split ? /\\([a-z]+)/.exec(input.slice(split.operator.start, split.operator.end))?.[1] : undefined;
  const bigSign = operator ? BIG_SIGNS[operator] : undefined;
  const sign = (glyph: string, testID: string) => (
    <OperatorSign glyph={glyph} testID={testID} at={split?.operator.start ?? piece.node.start} led={lead !== null} {...kit} />
  );
  if (integral) {
    return (
      <>
        {lead}
        <View style={s.atom} testID="math-integral">
          {sign("∫", "math-integral-sign")}
          <View style={s.integralLimits} testID="math-integral-limits">
            <ScriptStack scripts={sup} {...kit} place="over" />
            <ScriptStack scripts={sub} {...kit} place="over" />
          </View>
        </View>
      </>
    );
  }
  if (!limits) {
    return (
      <View style={s.atom}>
        {base}
        {piece.scripts.length > 0 ? (
          <ScriptStack scripts={piece.scripts} {...kit} />
        ) : null}
      </View>
    );
  }
  return (
    <>
      {lead}
      <View style={s.limitAtom}>
        <ScriptStack scripts={sup} {...kit} place="over" />
        {bigSign ? sign(bigSign, "math-big-sign") : base}
        <ScriptStack scripts={sub} {...kit} place="over" />
      </View>
    </>
  );
}

/** A drawn sign at its script's size. */
const inScript = (sign: { fontSize: number; lineHeight: number }, base: number, size: number) =>
  size < base && { fontSize: (sign.fontSize * size) / base, lineHeight: (sign.lineHeight * size) / base };

/** A drawn ∫, ∑ or ∏: a tap puts the caret before it, drawn here when no text before it draws it. */
function OperatorSign({ glyph, testID, at, led, caret, before, onMoveCaret }: {
  glyph: string; testID: string; at: number; led: boolean;
  caret: number; before: number; onMoveCaret?: (pos: number) => void;
}) {
  const s = useDraftStyles();
  const { base, size } = useContext(MathDraftSize);
  // In a script (`x^{\sum …}`) it is the script's size.
  const scaled = inScript(s.integralSign, base, size);
  return (
    <Pressable onPress={() => onMoveCaret?.(at)} style={s.slotRow} accessible={false}>
      {caret === at && at > before && !led ? <MathComposerCaret testID={`${testID}-caret`} between /> : null}
      <Text style={[s.integralSign, scaled]} testID={testID}>{glyph}</Text>
    </Pressable>
  );
}

function ScriptStack({
  scripts,
  input,
  caret,
  before,
  after,
  onMoveCaret,
  place = "side",
}: {
  scripts: ScriptNode[];
  input: string;
  caret: number;
  before: number;
  after: number;
  onMoveCaret?: (pos: number) => void;
  place?: "side" | "over";
}) {
  const s = useDraftStyles();
  if (scripts.length === 0) return null;
  const sup = scripts.filter((node) => node.mark === "^");
  const sub = scripts.filter((node) => node.mark === "_");
  const lift = place === "side" && sup.length > 0 && sub.length === 0;
  const drop = place === "side" && sub.length > 0 && sup.length === 0;
  return (
    <View
      testID="math-script-stack"
      style={[place === "side" ? s.scriptStack : s.scriptOver, lift && s.scriptLift, drop && s.scriptDrop]}
    >
      {[...sup, ...sub].map((node) => (
        <DraftPiece
          key={`${node.mark}-${node.start}`}
          node={node}
          input={input}
          caret={caret}
          before={before}
          after={after}
          onMoveCaret={onMoveCaret}
        />
      ))}
    </View>
  );
}

type PieceProps = {
  input: string;
  caret: number;
  before: number;
  after: number;
  onMoveCaret?: (pos: number) => void;
  /** In the draft's own row, where a last italic letter needs room to lean (`P` drew as `F`). */
  top?: boolean;
  /** The text before it ends where it starts, and draws the caret that stands there. */
  led?: boolean;
  /** The script after the piece: as in TeX its last letter sits against a subscript, and leans before a superscript. */
  script?: "sub" | "sup";
};

/** What a piece draws with: the draft and caret, the styles, and its slots' shared props. */
type PieceKit = PieceProps & {
  s: DraftStyles;
  theme: Theme;
  slot: { text: string; caret: number; before: number; after: number; onMoveCaret?: (pos: number) => void };
} & MathDraftSizes;

type PieceRenderer<K extends DrawnNode["kind"]> = (
  node: Extract<DrawnNode, { kind: K }>,
  kit: PieceKit,
) => ReactElement | null;

/** A run of plain draft text, its caret at an end or between two characters; a tap puts the caret at the nearest character. */
function TextRun({ node, kit }: { node: Extract<DraftNode, { kind: "text" }>; kit: PieceKit }) {
  const { input, caret, before, after, onMoveCaret, top, led, script, s, theme, base, size } = kit;
  const widthRef = useRef(0);
  const parts = eachSideOf(caret, input, node.start, node.end).map((part) => ({ ...part, runs: textRuns(input, part.start, part.end) }));
  if (parts.every((part) => part.runs.length === 0)) return null;
  const start = input[node.start] === "$" ? node.start + 1 : node.start;
  const end = input[node.end - 1] === "$" ? node.end - 1 : node.end;
  return (
    <Pressable
      testID="math-slot-text"
      onLayout={(e) => {
        widthRef.current = e.nativeEvent.layout.width;
      }}
      onPress={(e) => onMoveCaret?.(stopNearest(input, start, end, e.nativeEvent.locationX, widthRef.current))}
      style={[s.textHit, node.joined && JOINED]}
      accessible={false}
    >
      <View style={s.slotRow}>
        {caret === start && start > before && !node.joined && !led ? (
          <MathComposerCaret testID="math-slot-text-caret-start" between />
        ) : null}
        {parts.map((part) => (
          <Fragment key={part.start}>
            {part.start !== node.start ? <MathComposerCaret testID="math-slot-text-caret" between /> : null}
            {part.runs.map((run, i) =>
              run.math ? (
                <MathText key={i} latex={spacedDraftMath(run.text, { termBefore: i === 0 && draftTermBefore(input, part.start), tight: size < base })} textColor={theme.text} fontSize={size} lean={part.end < node.end || i < part.runs.length - 1 ? top : script === "sup" || (top && !script)} />
              ) : (
                <Text key={i} style={[s.prose, { fontSize: size }]}>
                  {run.text}
                </Text>
              ),
            )}
          </Fragment>
        ))}
        {caret === end && end < after ? <MathComposerCaret testID="math-slot-text-caret" between /> : null}
      </View>
    </Pressable>
  );
}

/** The caret stop a tap at `x` on a run `width` wide means: the nearest, its characters taken as equal. */
function stopNearest(input: string, start: number, end: number, x: number, width: number): number {
  if (width <= 0) return x < 8 ? start : end;
  const stops = caretStopsBetween(input, start, end);
  const at = Math.round((x / width) * (stops.length - 1));
  return stops[Math.max(0, Math.min(stops.length - 1, at))] ?? end;
}

const textPiece: PieceRenderer<"text"> = (node, kit) => <TextRun node={node} kit={kit} />;

const fracPiece: PieceRenderer<"frac"> = (node, { s, slot }) => (
  <View style={s.frac} testID="math-frac">
    <EditSlot {...slot} group={node.num} testID="math-slot-num" />
    <View style={s.vinculum} testID="math-vinculum" />
    <EditSlot {...slot} group={node.den} testID="math-slot-den" />
  </View>
);

const sqrtPiece: PieceRenderer<"sqrt"> = (node, { theme, slot, base, size }) => (
  <DraftRadical
    color={theme.text}
    indexEmpty={node.index != null && node.index.close - node.index.open === 1}
    index={
      node.index ? (
        <MathDraftSize.Provider value={{ base, size: Math.round(size * RADICAL_INDEX_RATIO) }}>
          <EditSlot {...slot} group={node.index} testID="math-slot-nroot-index" compact />
        </MathDraftSize.Provider>
      ) : null
    }
  >
    <EditSlot {...slot} group={node.body} testID="math-slot-sqrt" compact />
  </DraftRadical>
);

const scriptPiece: PieceRenderer<"script"> = (node, { s, slot, base, size }) => {
  const sub = node.mark === "_";
  return (
    <View style={s.inline} testID={sub ? "math-sub" : "math-sup"}>
      <View style={sub ? s.sub : s.sup}>
        <MathDraftSize.Provider value={{ base, size: scriptSize(size) }}>
          <EditSlot {...slot} group={node.body} testID={sub ? "math-slot-sub" : "math-slot-sup"} />
        </MathDraftSize.Provider>
      </View>
    </View>
  );
};

const bracePiece: PieceRenderer<"brace"> = (node, { s, slot }) => (
  <View style={s.inline} testID="math-brace">
    <EditSlot {...slot} group={node.body} testID="math-slot-brace" />
  </View>
);

const absPiece: PieceRenderer<"abs"> = (node, { s, slot, size }) => (
  <View style={s.inline} testID="math-abs">
    <Text style={[s.prose, { fontSize: size }]}>|</Text>
    <EditSlot {...slot} group={node.body} testID="math-slot-abs" />
    <Text style={[s.prose, { fontSize: size }]}>|</Text>
  </View>
);

const binomPiece: PieceRenderer<"binom"> = (node, { s, slot, size }) => (
  <View style={s.inline} testID="math-binom">
    <Text style={[s.prose, { fontSize: size }]}>C(</Text>
    <EditSlot {...slot} group={node.n} testID="math-slot-binom-n" />
    <Text style={[s.prose, { fontSize: size }]}>,</Text>
    <EditSlot {...slot} group={node.k} testID="math-slot-binom-k" />
    <Text style={[s.prose, { fontSize: size }]}>)</Text>
  </View>
);

/** Equations to solve together, one to a row. */
const casesPiece: PieceRenderer<"cases"> = (node, { input, slot, theme }) => (
  <DraftCases color={theme.text} rows={node.rows.map((row) => input.slice(row.open + 1, row.close))}>
    {node.rows.map((row, i) => (
      <EditSlot key={i} {...slot} group={row} testID={`math-slot-row-${i + 1}`} />
    ))}
  </DraftCases>
);

const vecPiece: PieceRenderer<"vec"> = (node, { s, slot, base, size }) => (
  <View style={s.vec} testID="math-vec">
    <Text style={[s.vecArrow, inScript(s.vecArrow, base, size)]}>→</Text>
    <EditSlot {...slot} group={node.body} testID="math-slot-vec" />
  </View>
);

/** `\sin(x)`, `[a]`, `\{1,2\}`, `\lfloor x \rfloor`: the opening, the slot, the close. */
const groupPiece: PieceRenderer<"group"> = (node, { s, slot, size }) => (
  <View style={s.inline} testID="math-group">
    <Text style={[s.prose, { fontSize: size }]}>{node.open}</Text>
    <EditSlot {...slot} group={node.body} testID="math-slot-group" />
    <Text style={[s.prose, { fontSize: size }]}>{node.close}</Text>
  </View>
);

/** An empty box where the draft waits for an input that has none of its own (`\int`, `\frac{d}{dx}`). */
const hintPiece: PieceRenderer<"hint"> = (node, { slot }) => (
  <EditSlot {...slot} group={{ open: node.start - 1, close: node.start }} testID="math-slot-hint" />
);

/** One renderer per draft node kind. */
const DRAFT_PIECES: { [K in DrawnNode["kind"]]: PieceRenderer<K> } = {
  text: textPiece,
  frac: fracPiece,
  sqrt: sqrtPiece,
  script: scriptPiece,
  brace: bracePiece,
  abs: absPiece,
  binom: binomPiece,
  cases: casesPiece,
  vec: vecPiece,
  group: groupPiece,
  hint: hintPiece,
};

function DraftPiece({ node, input, caret, before, after, onMoveCaret, top, led, script }: PieceProps & { node: DrawnNode }) {
  const theme = useTheme();
  const s = useDraftStyles();
  const { base, size } = useContext(MathDraftSize);
  const slot = { text: input, caret, before, after, onMoveCaret };
  const render = DRAFT_PIECES[node.kind] as PieceRenderer<DrawnNode["kind"]>;
  return render(node, { input, caret, before, after, onMoveCaret, top, led, script, s, theme, slot, base, size });
}

/** What one box of the draft draws, and the places in it still waiting for an input. */
function drawnInBox(text: string, group: LatexGroup, sent: boolean): { nested: DrawnNode[]; hints: number[] } {
  const inner = text.slice(group.open + 1, group.close);
  const found = inner ? shiftDraftNodes(findDraftNodes(inner), group.open + 1) : [];
  const hints = inner && !sent ? inputHints(text, found, group.open + 1, group.close) : [];
  return { nested: withInputHints(found, hints), hints };
}

/** One line of maths as `MathText` lays it out: an empty box stands as tall, so what fills it moves nothing. */
const lineBox = (size: number, compact: boolean) => ((compact ? SQRT_LINE_AT_16 : BODY_LINE_AT_16) * size) / 16;

function EmptyBox({ active, testID }: { active: boolean; testID: string }) {
  const s = useDraftStyles();
  if (!active) return <View style={s.placeholder} testID={`${testID}-placeholder`} />;
  return (
    <View style={[s.placeholder, s.placeholderActive]} testID={`${testID}-active`}>
      <MathComposerCaret testID={`${testID}-caret`} />
    </View>
  );
}

function EditSlot({
  text,
  group,
  caret,
  before,
  after,
  testID,
  onMoveCaret,
  compact = false,
}: {
  text: string;
  group: LatexGroup;
  caret: number;
  before: number;
  after: number;
  testID: string;
  onMoveCaret?: (pos: number) => void;
  /** Radicand slot: the bar is this slot's top border, so the content needs a
   * tight line box or the digits hang well below it. */
  compact?: boolean;
}) {
  const theme = useTheme();
  const s = useDraftStyles();
  const { base, size } = useContext(MathDraftSize);
  const sent = useContext(InSentBubble);
  const widthRef = useRef(0);
  const { fontScale } = useWindowDimensions();
  const inner = text.slice(group.open + 1, group.close);
  const empty = inner.length === 0;
  const { nested, hints } = drawnInBox(text, group, sent);
  const inHint = hints.includes(caret);
  const pieceCaret = inHint ? -1 : caret;
  // Text in the box draws the caret at its own ends; a fraction there leaves it to the box.
  const structured = nested.some((node) => node.kind !== "text");
  const parts = eachSideOf(caret, text, group.open + 1, group.close).map((part) => text.slice(part.start, part.end));
  const focus = innermostSlot(text, caret);
  // A hint's box is no group of the text: the caret at its place is in it.
  const active = empty ? caret === group.close : focus != null && focus.open === group.open && focus.close === group.close;
  const atStart = active && !inHint && caret === group.open + 1;
  const atEnd = active && !inHint && caret === group.close;
  return (
    <Pressable
      testID={testID}
      onLayout={(e) => {
        widthRef.current = e.nativeEvent.layout.width;
      }}
      onPress={(e) => {
        if (!inner) {
          onMoveCaret?.(group.close);
          return;
        }
        const width = widthRef.current;
        const x = e.nativeEvent.locationX;
        const atFront = width > 0 && x < width / 2;
        // Drawn maths in the box takes its own taps: one beside it means the box's nearer end.
        const nearer = atFront ? group.open + 1 : group.close;
        onMoveCaret?.(structured || width <= 0 ? nearer : stopNearest(text, group.open + 1, group.close, x, width));
      }}
      // A filled script hugs its text: the tap-target width read as a gap after the base.
      style={[s.slot, !empty && size < base && s.slotTight, empty && { minHeight: lineBox(size, compact) * fontScale }]}
      accessible={false}
    >
      <View style={s.slotRow}>
        {structured ? (
          <>
            {atStart && nested[0]!.kind !== "text" ? <MathComposerCaret testID={`${testID}-caret-start`} between /> : null}
            {clusterDraftNodes(nested).map((piece, i, pieces) => (
              <Fragment key={`${piece.node.kind}-${piece.node.start}-${i}`}>
                {caretBetween(pieces, i, pieceCaret) ? <MathComposerCaret testID={`${testID}-caret-between`} between /> : null}
                <DraftAtom
                  piece={piece}
                  input={text}
                  caret={piece.node.kind === "hint" ? caret : pieceCaret}
                  before={before}
                  after={after}
                  onMoveCaret={onMoveCaret}
                />
              </Fragment>
            ))}
            {atEnd && nested.at(-1)!.kind !== "text" ? <MathComposerCaret testID={`${testID}-caret-end`} between /> : null}
          </>
        ) : (
          <>
            {inner && atStart ? <MathComposerCaret testID={`${testID}-caret-start`} between /> : null}
            {inner ? parts.map((part, i) => (
              <Fragment key={i}>
                {i > 0 ? <MathComposerCaret testID={`${testID}-caret-inside`} between /> : null}
                <MathText latex={spacedDraftMath(part, { termBefore: i > 0 && draftTermBefore(text, caret), tight: size < base })} textColor={theme.text} compact={compact} fontSize={size} />
              </Fragment>
            )) : <EmptyBox active={active} testID={testID} />}
            {inner && atEnd ? <MathComposerCaret testID={`${testID}-caret-end`} between /> : null}
          </>
        )}
      </View>
    </Pressable>
  );
}
