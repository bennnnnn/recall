import { Fragment, memo, useContext, useMemo, useRef, type ReactElement } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { ResettableErrorBoundary } from "@/components/ResettableErrorBoundary";
import { reportMathDraftCrash } from "@/lib/sentry";
import { MathDraftSize, type MathDraftSizes } from "@/features/chat/components/mathDraftSize";
import { DraftRadical, RADICAL_INDEX_RATIO } from "@/features/chat/components/DraftRadical";
import { MathComposerCaret } from "@/features/chat/components/MathComposerCaret";
import { MathText } from "@/components/rich/MathText";
import { splitInlineMath } from "@/lib/markdown/preprocess";
import { caretStops } from "@/lib/math/keyboard/caretStops";
import { findDraftNodes, shiftDraftNodes, type DraftNode } from "@/lib/math/keyboard/draftNodes";
import { caretAfterExpression, caretBeforeExpression } from "@/lib/math/keyboard/draftSlots";
import { DRAFT_TEXT_SIZE, draftShowsMathPreview, cutText, draftTermBefore, scriptSize, spacedDraftMath, spokenDraft, splitBeforeOperator, textRuns } from "@/lib/math/keyboard/draftText";
import { healDroppedCommandSlash } from "@/lib/math/healMathSource";
import { innermostSlot, type LatexGroup } from "@/lib/math/keyboard/symbols";
import { latexNeedsTallLine, MATH_TALL_LINE_HEIGHT } from "@/lib/math/text";
import { MATH_FONT, mathFace } from "@/lib/theme/fonts";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";

export const MATH_DRAFT_PREVIEW_HEIGHT = 48;


type ScriptNode = Extract<DraftNode, { kind: "script" }>;

/** ∑, ∏, and lim carry their scripts above and below. A definite integral is drawn separately. */
const LIMIT_BASE = /\\(?:sum|prod|lim)\s*$/;

const INTEGRAL_BASE = /\\int\s*$/;
const INTEGRAL_SIGN_SIZE = 32;
const INTEGRAL_SIGN_LINE = 36;

function isLimitBase(input: string, node: DraftNode): boolean {
  return node.kind === "text" && LIMIT_BASE.test(input.slice(node.start, node.end).replace(/\$/g, ""));
}

function isIntegralBase(input: string, node: DraftNode): boolean {
  return node.kind === "text" && INTEGRAL_BASE.test(input.slice(node.start, node.end).replace(/\$/g, ""));
}

/** A superscript or subscript belongs on the previous symbol, not as the next item in the row. */
function clusterDraftNodes(nodes: DraftNode[]): { node: DraftNode; scripts: ScriptNode[] }[] {
  const groups: { node: DraftNode; scripts: ScriptNode[] }[] = [];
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
      <DrawnDraft {...props} />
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
  const nodes = useMemo(
    () => cutText(mathInput, findDraftNodes(mathInput), showCaret ? viewCaret : -1, lineHeight !== undefined),
    [lineHeight, mathInput, showCaret, viewCaret],
  );
  const parts = useMemo(() => splitInlineMath(mathInput), [mathInput]);
  const before = caretBeforeExpression(mathInput);
  const after = caretAfterExpression(mathInput);
  const tall = parts.some((p) => p.type === "math" && latexNeedsTallLine(p.value));
  if (!draftShowsMathPreview(input)) return null;
  const liveCaret = showCaret && viewCaret >= 0;
  const showBeforeCaret = liveCaret && viewCaret <= before && viewCaret < after;
  const showAfterCaret = liveCaret && viewCaret >= after;

  const pieces = clusterDraftNodes(nodes);
  const pieceCaret = liveCaret ? viewCaret : -1;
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
          style={[s.edge, { minHeight: lineHeight }]}
          accessible={false}
        >
          {showBeforeCaret ? <MathComposerCaret testID="math-slot-before-caret" /> : null}
        </Pressable>
      )}
      {pieces.map((piece) => (
        <DraftAtom
          key={`${piece.node.kind}-${piece.node.start}`}
          piece={piece}
          input={mathInput}
          caret={pieceCaret}
          before={before}
          after={after}
          onMoveCaret={onMoveCaret}
          top
        />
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

/** The drawing's styles at this text size (the draft's own, or the provider's). */
function useDraftStyles(own?: number) {
  const theme = useTheme();
  const { base } = useContext(MathDraftSize);
  const size = own ?? base;
  return useMemo(() => makeStyles(theme, size), [theme, size]);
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
  piece: { node: DraftNode; scripts: ScriptNode[] };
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
  const base = <DraftPiece node={split?.operator ?? piece.node} {...kit} top={top} script={sup.length ? "sup" : sub.length ? "sub" : undefined} />;
  if (integral) {
    return (
      <>
        {lead}
        <View style={s.atom} testID="math-integral">
          <Text style={s.integralSign} testID="math-integral-sign">
            ∫
          </Text>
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
        {base}
        <ScriptStack scripts={sub} {...kit} place="over" />
      </View>
    </>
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
  /** The script after the piece: as in TeX its last letter sits against a subscript, and leans before a superscript. */
  script?: "sub" | "sup";
};

/** What a piece draws with: the draft and caret, the styles, and its slots' shared props. */
type PieceKit = PieceProps & {
  s: ReturnType<typeof makeStyles>;
  theme: Theme;
  slot: { text: string; caret: number; before: number; after: number; onMoveCaret?: (pos: number) => void };
} & MathDraftSizes;

type PieceRenderer<K extends DraftNode["kind"]> = (
  node: Extract<DraftNode, { kind: K }>,
  kit: PieceKit,
) => ReactElement | null;

/** A run of plain draft text, its caret at an end; a tap puts the caret at the nearest character. */
function TextRun({ node, kit }: { node: Extract<DraftNode, { kind: "text" }>; kit: PieceKit }) {
  const { input, caret, before, after, onMoveCaret, top, script, s, theme, base, size } = kit;
  const widthRef = useRef(0);
  const runs = textRuns(input, node.start, node.end);
  if (runs.length === 0) return null;
  const start = input[node.start] === "$" ? node.start + 1 : node.start;
  const end = input[node.end - 1] === "$" ? node.end - 1 : node.end;
  return (
    <Pressable
      testID="math-slot-text"
      onLayout={(e) => {
        widthRef.current = e.nativeEvent.layout.width;
      }}
      onPress={(e) => onMoveCaret?.(stopNearest(input, start, end, e.nativeEvent.locationX, widthRef.current))}
      style={[s.textHit, node.joined && s.textJoined]}
      accessible={false}
    >
      <View style={s.slotRow}>
        {caret === start && start > before && !node.joined ? (
          <MathComposerCaret testID="math-slot-text-caret-start" />
        ) : null}
        {runs.map((run, i) =>
          run.math ? (
            <MathText key={i} latex={spacedDraftMath(run.text, { termBefore: i === 0 && draftTermBefore(input, node.start), tight: size < base })} textColor={theme.text} fontSize={size} lean={i < runs.length - 1 ? top : script === "sup" || (top && !script)} />
          ) : (
            <Text key={i} style={[s.prose, { fontSize: size }]}>
              {run.text}
            </Text>
          ),
        )}
        {caret === end && end < after ? <MathComposerCaret testID="math-slot-text-caret" between /> : null}
      </View>
    </Pressable>
  );
}

/** The caret stop a tap at `x` on a run `width` wide means: the nearest, its characters taken as equal. */
function stopNearest(input: string, start: number, end: number, x: number, width: number): number {
  if (width <= 0) return x < 8 ? start : end;
  const stops = caretStops(input, start).filter((stop) => stop >= start && stop <= end);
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

const sqrtPiece: PieceRenderer<"sqrt"> = (node, { theme, slot, size }) => (
  <DraftRadical
    color={theme.text}
    index={
      node.index ? (
        <EditSlot {...slot} group={node.index} testID="math-slot-nroot-index" fontSize={Math.round(size * RADICAL_INDEX_RATIO)} compact />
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

const vecPiece: PieceRenderer<"vec"> = (node, { s, slot }) => (
  <View style={s.vec} testID="math-vec">
    <Text style={s.vecArrow}>→</Text>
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

/** One renderer per draft node kind. */
const DRAFT_PIECES: { [K in DraftNode["kind"]]: PieceRenderer<K> } = {
  text: textPiece,
  frac: fracPiece,
  sqrt: sqrtPiece,
  script: scriptPiece,
  brace: bracePiece,
  abs: absPiece,
  binom: binomPiece,
  vec: vecPiece,
  group: groupPiece,
};

function DraftPiece({ node, input, caret, before, after, onMoveCaret, top, script }: PieceProps & { node: DraftNode }) {
  const theme = useTheme();
  const s = useDraftStyles();
  const { base, size } = useContext(MathDraftSize);
  const slot = { text: input, caret, before, after, onMoveCaret };
  const render = DRAFT_PIECES[node.kind] as PieceRenderer<DraftNode["kind"]>;
  return render(node, { input, caret, before, after, onMoveCaret, top, script, s, theme, slot, base, size });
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
  fontSize,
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
  fontSize?: number;
}) {
  const theme = useTheme();
  const s = useDraftStyles();
  const { base, size } = useContext(MathDraftSize);
  const widthRef = useRef(0);
  const inner = text.slice(group.open + 1, group.close);
  const empty = inner.length === 0;
  const nested = inner ? cutText(text, shiftDraftNodes(findDraftNodes(inner), group.open + 1), caret, false) : [];
  const structured = nested.some((node) => node.kind !== "text");
  /** `12|34` in a box of plain text: the parts each side of the caret. */
  const parts = nested.map((node) => text.slice(node.start, node.end));
  const focus = innermostSlot(text, caret);
  const active =
    focus != null && focus.open === group.open && focus.close === group.close;
  const atStart = active && caret === group.open + 1;
  const atEnd = active && caret === group.close;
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
        const atFront = width > 0 && e.nativeEvent.locationX < width / 2;
        onMoveCaret?.(atFront ? group.open + 1 : group.close);
      }}
      // A filled script hugs its text: the tap-target width read as a gap after the base.
      style={[s.slot, !empty && size < base && s.slotTight, empty && s.slotActive]}
      accessible={false}
    >
      <View style={s.slotRow}>
        {structured ? (
          clusterDraftNodes(nested).map((piece, i) => (
            <DraftAtom
              key={`${piece.node.kind}-${piece.node.start}-${i}`}
              piece={piece}
              input={text}
              caret={caret}
              before={before}
              after={after}
              onMoveCaret={onMoveCaret}
            />
          ))
        ) : (
          <>
            {inner && atStart ? <MathComposerCaret testID={`${testID}-caret-start`} /> : null}
            {inner ? parts.map((part, i) => (
              <Fragment key={i}>
                {i > 0 ? <MathComposerCaret testID={`${testID}-caret-inside`} between /> : null}
                <MathText latex={spacedDraftMath(part, { termBefore: i > 0 && draftTermBefore(text, caret), tight: (fontSize ?? size) < base })} textColor={theme.text} compact={compact} fontSize={fontSize ?? size} />
              </Fragment>
            )) : active ? (
              <View style={s.placeholderActive}>
                <MathComposerCaret testID={`${testID}-caret`} />
              </View>
            ) : (
              <View style={s.placeholder} testID={`${testID}-placeholder`} />
            )}
            {inner && atEnd ? <MathComposerCaret testID={`${testID}-caret-end`} /> : null}
          </>
        )}
      </View>
    </Pressable>
  );
}

const makeStyles = (theme: Theme, size: number) => {
  const at = (length: number) => Math.round((length * size) / DRAFT_TEXT_SIZE);
  return StyleSheet.create({
    wrap: {
      alignSelf: "flex-start",
      width: "100%",
      minHeight: MATH_DRAFT_PREVIEW_HEIGHT,
      justifyContent: "center",
      paddingHorizontal: 2,
      marginBottom: 2,
    },
    sent: {
      minHeight: 0,
      marginBottom: 0,
    },
    row: {
      flexDirection: "row",
      flexWrap: "wrap",
      alignItems: "center",
      justifyContent: "flex-start",
      gap: 1,
    },
    atom: {
      flexDirection: "row",
      alignItems: "center",
    },
    limitAtom: {
      alignItems: "center",
    },
    integralSign: {
      ...mathFace(MATH_FONT),
      fontSize: at(INTEGRAL_SIGN_SIZE),
      lineHeight: at(INTEGRAL_SIGN_LINE),
      color: theme.text,
    },
    integralLimits: {
      height: at(INTEGRAL_SIGN_LINE),
      marginLeft: Space.xxs,
      justifyContent: "space-between",
    },
    // The base keeps 2pt of tap padding on its right; the script sits against
    // the letter, as `x²` does in a reply.
    scriptStack: {
      marginLeft: -2,
      alignItems: "flex-start",
    },
    scriptOver: {
      alignItems: "center",
    },
    scriptLift: { marginBottom: at(6) },
    scriptDrop: { marginTop: at(6) },
    inline: {
      flexDirection: "row",
      alignItems: "center",
    },
    // Slot text, function names and delimiters (| C( , )) are part of the
    // formula: the math face, not the system font beside KaTeX slots.
    prose: {
      ...mathFace(MATH_FONT),
      fontSize: size,
      color: theme.text,
    },
    frac: {
      alignItems: "center",
      minWidth: at(16),
    },
    vinculum: {
      alignSelf: "stretch",
      height: StyleSheet.hairlineWidth,
      backgroundColor: theme.text,
      marginVertical: 2,
    },
    vec: {
      alignItems: "center",
    },
    vecArrow: {
      ...mathFace(MATH_FONT),
      fontSize: at(12),
      lineHeight: at(12),
      color: theme.text,
      marginBottom: -2,
    },
    sup: { marginBottom: 2 },
    sub: { marginTop: 2 },
    slot: {
      minWidth: at(12),
      minHeight: at(16),
      alignItems: "center",
      justifyContent: "center",
      paddingHorizontal: 1,
    },
    slotTight: {
      minWidth: 0,
      paddingHorizontal: 0,
    },
    slotActive: {
      backgroundColor: theme.primaryLight,
      borderRadius: 4,
    },
    slotRow: {
      flexDirection: "row",
      alignItems: "center",
    },
    textHit: {
      paddingHorizontal: 2,
      minHeight: at(22),
      justifyContent: "center",
    },
    // A piece cut from the text before it sits against it: one number, not two.
    textJoined: { paddingLeft: 0, marginLeft: -3 },
    placeholder: {
      width: at(10),
      height: at(14),
    },
    placeholderActive: {
      width: at(10),
      height: at(14),
      alignItems: "center",
      justifyContent: "center",
    },
    edge: {
      minWidth: 6,
      minHeight: at(22),
      alignItems: "center",
      justifyContent: "center",
    },
  });
};
