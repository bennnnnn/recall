import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  Keyboard,
  Platform,
  type TextInputSelectionChangeEvent,
} from "react-native";

import { mathKeyboardRequests } from "@/features/chat/model/mathKeyboardRequest";
import { clipboardIsImageOnly } from "@/lib/clipboard";
import {
  autoAdvanceNextEmptySlot,
  caretOnStop,
  caretStepLeft,
  caretStepRight,
  MATH_KEYBOARD_SYMBOLS,
  type MathKeyboardGroup,
  spliceMathInsert,
  tapAdvancesToNextSlot,
  type MathKeyboardSymbol,
  type TextSelection,
} from "@/lib/math/keyboard/symbols";
import { isPadMathDraft, notePadMathDraft } from "@/features/chat/model/padMathDrafts";
import { caretAfterMathBarClose, nativeEditRange } from "@/lib/math/keyboard/composerChange";
import { applyPinnedTextChange } from "@/lib/math/keyboard/pinnedChange";
import {
  extractInsertedDelta,
  isMostlyProsePaste,
  shouldProbeClipboardForImagePaste,
  normalizePadPaste,
} from "@/lib/math/keyboard/pasteNormalize";
import { caretAfterExpression, spliceMathBackspace } from "@/lib/math/keyboard/draftSlots";
import {
  droppedOnlySlash,
  hasBareCommand,
  healDroppedCommandSlash,
} from "@/lib/math/healMathSource";
import { joinsCommandName } from "@/lib/math/commandName";
import { insideInlineMath } from "@/lib/math/keyboard/draftText";
import { mathPadHeight } from "@/lib/math/keyboard/pad";
import { useLatestRef } from "@/lib/latestRef";
import { useAndroidBack } from "@/ui/overlay/useAndroidBack";

function hasEditableMath(text: string): boolean {
  return text.includes("$") && !isMostlyProsePaste(text);
}

/**
 * The last height the phone's own keyboard reported. Module scope, so a pad
 * opened with the keyboard already down still matches it, and the pad is the
 * same height every time it opens.
 */
let lastSystemKeyboardHeight = 0;

function rememberSystemKeyboard(height: number | undefined) {
  if (height && height > 0) lastSystemKeyboardHeight = height;
}

function useRememberSystemKeyboardHeight() {
  useEffect(() => {
    const event = Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow";
    const sub = Keyboard.addListener(event, (e) => rememberSystemKeyboard(e.endCoordinates.height));
    return () => sub.remove();
  }, []);
}

/**
 * A draft brought back (another chat's, or one saved as the app closed), its caret at the end:
 * maths the math keyboard wrote show drawn, the caret pinned there. Text typed on the phone's
 * keyboard, `$` and all, stays text with the phone's caret.
 */
function restoredDraft(input: string): { math: boolean; caret: TextSelection; pin: TextSelection | null } {
  const math = isPadMathDraft(input) && hasEditableMath(input);
  const caret = { start: input.length, end: input.length };
  return { math, caret, pin: math ? caret : null };
}

/**
 * Where the pad opens on a draft whose caret stands after its closing `$`, in the message's
 * words, as closing the pad or restoring a draft leaves it: back inside the maths. A key typed
 * after the `$` was no part of the sum it looked like. One the phone's keyboard left inside a
 * symbol's code (`\p|i`) goes before the symbol. Null: the caret stays.
 */
function caretOnPad(text: string, caret: TextSelection): TextSelection | null {
  // The last `$` closes a formula: "costs 5$" holds none, and `$$…$$` closes with two.
  const closes = /[^\\$]\$$/.test(text) && (text.match(/(?<!\\)\$/g)?.length ?? 0) % 2 === 0;
  if (!hasEditableMath(text) || caret.start !== caret.end) return null;
  const at = caret.start === text.length && closes ? caretAfterExpression(text) : caretOnStop(text, caret.start);
  return at === caret.start ? null : { start: at, end: at };
}

/** The draft a pad paste makes: it replaces the selection, as the field's own paste does. */
export type PastedDraft = { draft: string; caret: number };

/**
 * One pasted formula joins the one the caret is in; more than one goes after it. Their own `$`
 * inside its `$…$` closed it halfway, and the page showed `\sqrt2` as code.
 */
function splicePaste(draft: string, sel: TextSelection, text: string): PastedDraft {
  let pasted = normalizePadPaste(text);
  let { start, end } = sel;
  if (pasted.includes("$") && insideInlineMath(draft, start) && !draft.slice(start, end).includes("$")) {
    const formula = /^\s*(\$\$?)([^$]+)\1\s*$/.exec(pasted)?.[2];
    const close = draft.indexOf("$", end);
    if (formula != null) pasted = formula.trim();
    else if (close !== -1) {
      start = end = close + 1;
      pasted = ` ${pasted}`;
    }
  }
  if (insideInlineMath(draft, start)) {
    // `\pi` then a pasted `x` is no `\pix`.
    if (joinsCommandName(draft.slice(0, start), pasted)) pasted = ` ${pasted}`;
    if (joinsCommandName(pasted, draft.slice(end))) pasted = `${pasted} `;
  }
  const before = draft.slice(0, start) + pasted;
  const made = before + draft.slice(end);
  return { draft: made, caret: caretOnPad(made, { start: before.length, end: before.length })?.start ?? before.length };
}

export function useMathKeyboardInsert(options: {
  input: string;
  draftRevision?: number;
  setInput: (text: string) => void;
  /** A pad key changed the draft: the user's own edit (the pad has no autocorrect to echo). */
  onPadEdit?: () => void;
  onImageOnlyPaste?: () => void;
}) {
  const { input, setInput, onPadEdit, onImageOnlyPaste, draftRevision = 0 } = options;
  const [mathBarOpen, setMathBarOpen] = useState(false);
  const [mathGroup, setMathGroup] = useState<MathKeyboardGroup>("basics");
  const [padHeight, setPadHeight] = useState(() => mathPadHeight(0));
  const [selection, setSelection] = useState<TextSelection>({ start: 0, end: 0 });
  const [forcedSelection, setForcedSelection] = useState<TextSelection | undefined>();
  // Mirrors of the two selections, so an event that repeats one (each typed
  // character reports the caret it already moved to) does not render the
  // composer again: React renders even for an unchanged value set right after an update.
  const selectionRef = useRef(selection);
  const forcedSelectionRef = useRef(forcedSelection);
  const [previewEnabled, setPreviewEnabled] = useState(false);
  const previewEnabledRef = useRef(false);
  const draftRevisionRef = useRef(draftRevision);
  // The draft whose math state this render shows; another draft shows no preview until reset.
  const [seenRevision, setSeenRevision] = useState(draftRevision);
  const pinRef = useRef<TextSelection | null>(null);
  const mathBarOpenRef = useRef(false);
  /** Outside tap hides the pad, but the next composer focus brings it back. ABC clears this. */
  const resumeMathRef = useRef(false);
  const [resumeMathOnFocus, setResumeMathOnFocus] = useState(false);
  const textRef = useLatestRef(input);
  useRememberSystemKeyboardHeight();
  const setPreview = useCallback((on: boolean) => {
    previewEnabledRef.current = on;
    setPreviewEnabled(on);
  }, []);

  /** The caret the composer shows, and the one forced onto the native field (undefined: native owns it). */
  const commitSelection = useCallback((next: TextSelection, forced: TextSelection | undefined) => {
    const current = selectionRef.current;
    if (current.start !== next.start || current.end !== next.end) {
      selectionRef.current = next;
      setSelection(next);
    }
    if (forced === undefined && forcedSelectionRef.current === undefined) return;
    forcedSelectionRef.current = forced;
    setForcedSelection(forced);
  }, []);

  // The ref: on a thread switch the layout effect below set it for the new draft; the state is the old one's.
  useEffect(() => {
    if (!input) setPreview(false);
    else if (previewEnabledRef.current && hasEditableMath(input)) notePadMathDraft(input);
  }, [input, previewEnabled, setPreview]);

  useLayoutEffect(() => {
    if (draftRevisionRef.current === draftRevision) return;
    draftRevisionRef.current = draftRevision;
    setSeenRevision(draftRevision);
    const restored = restoredDraft(input);
    setPreview(restored.math);
    mathBarOpenRef.current = false;
    setMathBarOpen(false);
    resumeMathRef.current = false;
    setResumeMathOnFocus(false);
    pinRef.current = restored.pin;
    commitSelection(restored.caret, restored.pin ?? undefined);
  }, [commitSelection, draftRevision, input, setPreview]);

  const pinSelection = useCallback((sel: TextSelection) => {
    pinRef.current = sel;
    commitSelection(sel, sel);
  }, [commitSelection]);

  const commitMathEdit = useCallback((text: string, caret: TextSelection) => {
    textRef.current = text;
    if (mathBarOpenRef.current) onPadEdit?.();
    setInput(text);
    pinSelection(caret);
  }, [onPadEdit, pinSelection, setInput, textRef]);

  useLayoutEffect(() => {
    if (!previewEnabledRef.current || !hasEditableMath(input)) return;
    const pin = pinRef.current ?? selection;
    const healed = healDroppedCommandSlash(input, pin.start, pin.end);
    if (healed.text === input) return;
    commitMathEdit(healed.text, { start: healed.start, end: healed.end });
  }, [commitMathEdit, input, selection]);

  const onSelectionChange = useCallback(
    (event: TextInputSelectionChangeEvent) => {
      const next = event.nativeEvent.selection;
      const pinned = pinRef.current;
      // Only explicit math edits use the preview caret. Ordinary typing,
      // including dollar signs and formulas, keeps the native caret.
      // The parked TextInput keeps the OS caret in the last LaTeX slot.
      if (pinned && previewEnabledRef.current && hasEditableMath(textRef.current)) {
        if (next.start !== pinned.start || next.end !== pinned.end) {
          // A new object even when equal: it puts the native caret back on the pin.
          forcedSelectionRef.current = { ...pinned };
          setForcedSelection(forcedSelectionRef.current);
        }
        return;
      }
      pinRef.current = next;
      commitSelection(next, undefined);
    },
    [commitSelection, textRef],
  );

  const onChangeText = useCallback(
    (next: string) => {
      const previous = textRef.current;
      const pin = pinRef.current ?? selection;
      const parked = previewEnabledRef.current && hasEditableMath(previous);
      // A native edit that only knocks the `\` off `\frac` is not a delete.
      // Keep the formula, or remove one math atom, and never show `frac{…}`.
      if (parked && hasBareCommand(next) && !hasBareCommand(previous)) {
        if (droppedOnlySlash(previous, next)) {
          const removed = spliceMathBackspace(previous, pin);
          const healed = healDroppedCommandSlash(
            removed.text,
            removed.selection.start,
            removed.selection.end,
          );
          commitMathEdit(healed.text, { start: healed.start, end: healed.end });
          return;
        }
        commitMathEdit(previous, pin);
        return;
      }
      // onChangeText does not identify a paste. Rewriting its delta can
      // corrupt ordinary/coalesced typing and race the native selection.
      const range = nativeEditRange(previous, next);
      const changed = parked
        ? applyPinnedTextChange(previous, next, pin)
        : { text: next, caret: range ? range.at + range.added.length : pin.start };
      const healed = parked
        ? healDroppedCommandSlash(changed.text, changed.caret, changed.caret)
        : { text: changed.text, start: changed.caret, end: changed.caret };
      textRef.current = healed.text;
      setInput(healed.text);
      const nextSelection = { start: healed.start, end: healed.end };
      if (parked) {
        pinSelection(nextSelection);
      } else {
        pinRef.current = nextSelection;
        commitSelection(nextSelection, undefined);
      }
      if (!changed.text) setPreview(false);
      const delta = extractInsertedDelta(previous, next);
      if (delta && onImageOnlyPaste && shouldProbeClipboardForImagePaste(delta)) {
        void clipboardIsImageOnly().then((imageOnly) => {
          if (imageOnly) onImageOnlyPaste();
        });
      }
    },
    [commitMathEdit, commitSelection, onImageOnlyPaste, pinSelection, selection, setInput, setPreview, textRef],
  );

  const openMathBar = useCallback(() => {
    if (mathBarOpenRef.current) return;
    rememberSystemKeyboard(Keyboard.metrics()?.height);
    if (hasEditableMath(textRef.current)) setPreview(true);
    const inside = caretOnPad(textRef.current, pinRef.current ?? selectionRef.current);
    if (inside) pinSelection(inside);
    setPadHeight(mathPadHeight(lastSystemKeyboardHeight));
    Keyboard.dismiss();
    resumeMathRef.current = true;
    setResumeMathOnFocus(true);
    mathBarOpenRef.current = true;
    setMathBarOpen(true);
  }, [pinSelection, setPreview, textRef]);

  /** The pad goes down for typing: the caret after the maths, and the next focus asks for the phone's keyboard. */
  const closeMathBar = useCallback(() => {
    if (!mathBarOpenRef.current) return;
    resumeMathRef.current = false;
    setResumeMathOnFocus(false);
    mathBarOpenRef.current = false;
    const caret = caretAfterMathBarClose(textRef.current);
    pinSelection({ start: caret, end: caret });
    setMathBarOpen(false);
  }, [pinSelection, textRef]);

  // Android Back puts the pad down as it puts the phone's keyboard down, and goes no further.
  useAndroidBack(mathBarOpen, closeMathBar);

  const onComposerFocus = useCallback(() => {
    if (!resumeMathRef.current || mathBarOpenRef.current) return;
    openMathBar();
  }, [openMathBar]);

  const insertSymbol = useCallback(
    (spec: MathKeyboardSymbol) => {
      setPreview(true);
      const sel = pinRef.current ?? selection;
      const text = textRef.current;
      const jump = tapAdvancesToNextSlot(text, sel.start, spec.id);
      if (jump != null) {
        pinSelection({ start: jump, end: jump });
        return;
      }
      // A key types into the box the caret is in, operators included: `(x+1)`
      // stays together. → leaves the box.
      const result = spliceMathInsert(text, sel, spec);
      const advanced = autoAdvanceNextEmptySlot(
        text,
        sel.start,
        result.text,
        result.selection.start,
        spec,
      );
      commitMathEdit(result.text, advanced != null ? { start: advanced, end: advanced } : result.selection);
    },
    [commitMathEdit, pinSelection, selection, setPreview, textRef],
  );

  const backspace = useCallback(() => {
    const sel = pinRef.current ?? selection;
    const result = spliceMathBackspace(textRef.current, sel);
    const healed = healDroppedCommandSlash(result.text, result.selection.start, result.selection.end);
    commitMathEdit(healed.text, { start: healed.start, end: healed.end });
  }, [commitMathEdit, selection, textRef]);

  const pastedDraft = useCallback(
    (text: string) => splicePaste(textRef.current, pinRef.current ?? selection, text), [selection, textRef]);
  const pasteText = useCallback(async (text: string, made: PastedDraft) => {
    if (!text) return;
    setPreview(true);
    const { draft, caret } = made;
    commitMathEdit(draft, { start: caret, end: caret });
  }, [commitMathEdit, setPreview]);

  const stepCaret = useCallback(
    (direction: "left" | "right") => {
      const sel = pinRef.current ?? selection;
      const text = textRef.current;
      let next: number;
      if (sel.start !== sel.end) {
        next = direction === "right" ? sel.end : sel.start;
      } else {
        next = direction === "right" ? caretStepRight(text, sel.start) : caretStepLeft(text, sel.start);
      }
      pinSelection({ start: next, end: next });
    },
    [pinSelection, selection, textRef],
  );

  const moveCaret = useCallback(
    (pos: number) => {
      const next = Math.max(0, Math.min(pos, textRef.current.length));
      pinSelection({ start: next, end: next });
    },
    [pinSelection, textRef],
  );

  const toggleMathBar = useCallback(() => {
    if (mathBarOpenRef.current) closeMathBar();
    else openMathBar();
  }, [closeMathBar, openMathBar]);

  return {
    mathBarOpen,
    showMathPreview: seenRevision === draftRevision && previewEnabled && hasEditableMath(input),
    padHeight,
    resumeMathOnFocus,
    toggleMathBar,
    openMathBar,
    onComposerFocus,
    mathGroup,
    setMathGroup,
    selection,
    forcedSelection,
    onSelectionChange,
    onChangeText,
    insertSymbol,
    backspace,
    pasteText,
    pastedDraft,
    moveCaret,
    stepCaret,
    symbols: MATH_KEYBOARD_SYMBOLS,
  };
}

/** The + sheet's "Math keyboard" row: `open` runs where the pad lives, the composer. */
export function useMathKeyboardRequests(open: () => void): void {
  useEffect(() => mathKeyboardRequests.subscribe(open), [open]);
}
