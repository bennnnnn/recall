// The glass view is native; in tests it is a plain view on a phone without Liquid Glass.
import { View } from "react-native";

export const GlassView = View;
export const GlassContainer = View;
export const isLiquidGlassAvailable = () => false;
export const isGlassEffectAPIAvailable = () => false;
