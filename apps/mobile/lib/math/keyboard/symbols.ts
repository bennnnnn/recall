export {
  MATH_KEYBOARD_GROUPS,
  MATH_KEYBOARD_SYMBOLS,
  spliceMathInsert,
  symbolA11yLabel,
  type MathKeyboardGroup,
  type MathKeyboardSymbol,
  type TextSelection,
} from "@/lib/math/keyboard/catalog";
export {
  autoAdvanceNextEmptySlot,
  caretInGroup,
  innermostSlot,
  readBraceGroup,
  readCommandPair,
  readBarGroup,
  readDelimGroup,
  tapAdvancesToNextSlot,
  type LatexGroup,
} from "@/lib/math/keyboard/slots";
export {
  padRows,
  type PadCell,
  type SymbolPage,
} from "@/lib/math/keyboard/pages";
export { caretOnStop, caretStepLeft, caretStepRight } from "@/lib/math/keyboard/caretStops";
