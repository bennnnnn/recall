import { useContext, useMemo } from "react";
import { StyleSheet } from "react-native";

import { calculatorTones } from "@/features/chat/components/calculatorTones";
import { MathDraftSize } from "@/features/chat/components/mathDraftSize";
import { fractionBar } from "@/lib/math/keyboard/draftRowWidth";
import { DRAFT_TEXT_SIZE } from "@/lib/math/keyboard/draftText";
import { useTheme, type Theme } from "@/lib/theme/colors";
import { MATH_FONT, mathFace } from "@/lib/theme/fonts";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";

export const MATH_DRAFT_PREVIEW_HEIGHT = 48;
const INTEGRAL_SIGN_SIZE = 32;
const INTEGRAL_SIGN_LINE = 36;

export type DraftStyles = ReturnType<typeof makeStyles>;

/** The drawing's styles at this text size (the draft's own, or the provider's). */
export function useDraftStyles(own?: number) {
  const theme = useTheme();
  const { base } = useContext(MathDraftSize);
  const size = own ?? base;
  return useMemo(() => makeStyles(theme, size), [theme, size]);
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
      minHeight: at(INTEGRAL_SIGN_LINE), // taller for a fraction as a limit
      marginHorizontal: Space.xxs,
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
      minWidth: fractionBar(size), // a bar over one digit is as wide in a script as in the row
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
    slotRow: {
      flexDirection: "row",
      alignItems: "center",
    },
    textHit: {
      paddingHorizontal: 2,
      minHeight: at(22),
      justifyContent: "center",
    },
    // An empty box still to fill, and the one the next key fills.
    placeholder: {
      width: at(12),
      height: at(16),
      borderRadius: Radius.row,
      backgroundColor: theme.control,
    },
    placeholderActive: {
      width: at(12),
      height: at(16),
      borderRadius: Radius.row,
      backgroundColor: calculatorTones(theme).primaryLight,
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
